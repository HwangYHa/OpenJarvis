//! Private Rust-parent/Python-child bootstrap transport for trusted UI sessions.
//!
//! This module is deliberately independent of Tauri commands: no WebView can
//! create a session or supply a proof.  The proof travels once via the spawned
//! child's inherited stdin and is never placed in argv, environment variables,
//! HTTP, or application logs.

use std::ffi::c_void;
use std::io;
use std::os::windows::io::AsRawHandle;
use std::time::Duration;

use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::windows::named_pipe::NamedPipeServer;
use tokio::time::timeout;

const VERSION: u8 = 1;
const MAX_FRAME: usize = 4096;
// Python first has to start the launcher and import the CLI. Keep that budget
// separate from the deadline for exchanging the authenticated proof frames.
// Python's connection retry budget in desktop_bootstrap.py matches this one.
const CONNECT_TIMEOUT: Duration = Duration::from_secs(30);
const FRAME_TIMEOUT: Duration = Duration::from_secs(5);
// The Python child initializes its engine and SecurityContext after the proof
// exchange and only then has a session to deliver.
const SESSION_TIMEOUT: Duration = Duration::from_secs(30);

#[link(name = "bcrypt")]
extern "system" {
    fn BCryptGenRandom(algorithm: isize, buffer: *mut u8, length: u32, flags: u32) -> i32;
}
#[link(name = "kernel32")]
extern "system" {
    fn GetNamedPipeClientProcessId(pipe: isize, pid: *mut u32) -> i32;
    fn GetCurrentProcess() -> isize;
    fn CloseHandle(handle: isize) -> i32;
    fn CreateNamedPipeW(
        name: *const u16,
        open_mode: u32,
        pipe_mode: u32,
        max_instances: u32,
        out_buffer_size: u32,
        in_buffer_size: u32,
        default_timeout: u32,
        security_attributes: *const SecurityAttributes,
    ) -> isize;
    fn CreateToolhelp32Snapshot(flags: u32, process_id: u32) -> isize;
    fn Process32FirstW(snapshot: isize, entry: *mut ProcessEntry32W) -> i32;
    fn Process32NextW(snapshot: isize, entry: *mut ProcessEntry32W) -> i32;
    fn LocalFree(memory: *mut c_void) -> *mut c_void;
}
#[link(name = "advapi32")]
extern "system" {
    fn OpenProcessToken(process: isize, desired_access: u32, token: *mut isize) -> i32;
    fn GetTokenInformation(
        token: isize,
        token_information_class: u32,
        token_information: *mut c_void,
        token_information_length: u32,
        return_length: *mut u32,
    ) -> i32;
    fn ConvertSidToStringSidW(sid: *const c_void, string_sid: *mut *mut u16) -> i32;
    fn ConvertStringSecurityDescriptorToSecurityDescriptorW(
        string_security_descriptor: *const u16,
        revision: u32,
        security_descriptor: *mut *mut c_void,
        security_descriptor_size: *mut u32,
    ) -> i32;
}

#[repr(C)]
struct SecurityAttributes {
    length: u32,
    security_descriptor: *mut c_void,
    inherit_handle: i32,
}

#[repr(C)]
struct ProcessEntry32W {
    size: u32,
    usage: u32,
    process_id: u32,
    default_heap_id: usize,
    module_id: u32,
    thread_count: u32,
    parent_process_id: u32,
    base_priority: i32,
    flags: u32,
    executable: [u16; 260],
}

const TOKEN_QUERY: u32 = 0x0008;
const TOKEN_USER: u32 = 1;
const SDDL_REVISION_1: u32 = 1;
const PIPE_ACCESS_DUPLEX: u32 = 0x0000_0003;
const FILE_FLAG_FIRST_PIPE_INSTANCE: u32 = 0x0008_0000;
const FILE_FLAG_OVERLAPPED: u32 = 0x4000_0000;
const PIPE_TYPE_BYTE: u32 = 0;
const PIPE_READMODE_BYTE: u32 = 0;
const PIPE_WAIT: u32 = 0;
const PIPE_REJECT_REMOTE_CLIENTS: u32 = 0x0000_0008;
const INVALID_HANDLE_VALUE: isize = -1;
const TH32CS_SNAPPROCESS: u32 = 0x0000_0002;

fn secure_random(buffer: &mut [u8]) -> io::Result<()> {
    const BCRYPT_USE_SYSTEM_PREFERRED_RNG: u32 = 0x0000_0002;
    let status = unsafe {
        BCryptGenRandom(
            0,
            buffer.as_mut_ptr(),
            buffer.len() as u32,
            BCRYPT_USE_SYSTEM_PREFERRED_RNG,
        )
    };
    if status < 0 {
        Err(io::Error::other("Windows CNG random generation failed"))
    } else {
        Ok(())
    }
}

fn current_user_sid() -> io::Result<String> {
    let mut token = 0isize;
    if unsafe { OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut token) } == 0 {
        return Err(io::Error::last_os_error());
    }
    let result = (|| {
        let mut required = 0u32;
        unsafe {
            GetTokenInformation(token, TOKEN_USER, std::ptr::null_mut(), 0, &mut required);
        }
        if required == 0 {
            return Err(io::Error::last_os_error());
        }
        let mut buffer = vec![0u8; required as usize];
        if unsafe {
            GetTokenInformation(
                token,
                TOKEN_USER,
                buffer.as_mut_ptr().cast(),
                required,
                &mut required,
            )
        } == 0
        {
            return Err(io::Error::last_os_error());
        }
        // TOKEN_USER begins with the SID pointer in the ABI on supported
        // Windows targets. We convert it to text before building the SDDL.
        let sid = unsafe { *(buffer.as_ptr().cast::<*const c_void>()) };
        let mut text = std::ptr::null_mut();
        if unsafe { ConvertSidToStringSidW(sid, &mut text) } == 0 {
            return Err(io::Error::last_os_error());
        }
        let length = unsafe {
            let mut count = 0usize;
            while *text.add(count) != 0 {
                count += 1;
            }
            count
        };
        let sid = String::from_utf16_lossy(unsafe { std::slice::from_raw_parts(text, length) });
        unsafe { LocalFree(text.cast()) };
        Ok(sid)
    })();
    unsafe { CloseHandle(token) };
    result
}

fn create_secure_pipe(full_name: &str) -> io::Result<NamedPipeServer> {
    let sid = current_user_sid()?;
    // Protected DACL: current desktop user, SYSTEM and Administrators only.
    // No Everyone/Anonymous ACE exists. The pipe additionally rejects remote
    // clients and is never inheritable by descendants.
    let sddl = format!("D:P(A;;GA;;;{sid})(A;;GA;;;SY)(A;;GA;;;BA)");
    let sddl_wide: Vec<u16> = sddl.encode_utf16().chain(Some(0)).collect();
    let mut descriptor = std::ptr::null_mut();
    if unsafe {
        ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl_wide.as_ptr(),
            SDDL_REVISION_1,
            &mut descriptor,
            std::ptr::null_mut(),
        )
    } == 0
    {
        return Err(io::Error::last_os_error());
    }
    let attributes = SecurityAttributes {
        length: std::mem::size_of::<SecurityAttributes>() as u32,
        security_descriptor: descriptor,
        inherit_handle: 0,
    };
    let wide_name: Vec<u16> = full_name.encode_utf16().chain(Some(0)).collect();
    let handle = unsafe {
        CreateNamedPipeW(
            wide_name.as_ptr(),
            PIPE_ACCESS_DUPLEX | FILE_FLAG_FIRST_PIPE_INSTANCE | FILE_FLAG_OVERLAPPED,
            PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
            1,
            MAX_FRAME as u32,
            MAX_FRAME as u32,
            CONNECT_TIMEOUT.as_millis() as u32,
            &attributes,
        )
    };
    unsafe { LocalFree(descriptor) };
    if handle == INVALID_HANDLE_VALUE {
        return Err(io::Error::last_os_error());
    }
    // The server owns this raw HANDLE from here and closes it on drop.
    unsafe { NamedPipeServer::from_raw_handle(handle as _) }
}

fn is_descendant_process(root_pid: u32, candidate_pid: u32) -> bool {
    if root_pid == candidate_pid {
        return true;
    }
    let snapshot = unsafe { CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0) };
    if snapshot == INVALID_HANDLE_VALUE {
        return false;
    }
    let mut parents = std::collections::HashMap::new();
    let mut entry = ProcessEntry32W {
        size: std::mem::size_of::<ProcessEntry32W>() as u32,
        usage: 0,
        process_id: 0,
        default_heap_id: 0,
        module_id: 0,
        thread_count: 0,
        parent_process_id: 0,
        base_priority: 0,
        flags: 0,
        executable: [0; 260],
    };
    let mut result = unsafe { Process32FirstW(snapshot, &mut entry) } != 0;
    while result {
        parents.insert(entry.process_id, entry.parent_process_id);
        entry.size = std::mem::size_of::<ProcessEntry32W>() as u32;
        result = unsafe { Process32NextW(snapshot, &mut entry) } != 0;
    }
    unsafe { CloseHandle(snapshot) };
    let mut current = candidate_pid;
    for _ in 0..32 {
        let Some(parent) = parents.get(&current).copied() else {
            return false;
        };
        if parent == root_pid {
            return true;
        }
        if parent == 0 || parent == current {
            return false;
        }
        current = parent;
    }
    false
}

#[derive(Clone)]
pub struct TrustedUiSession {
    pub session_id: String,
    pub token: String,
    pub csrf: String,
}

pub struct BootstrappedApproval {
    pub session: TrustedUiSession,
    pub renewal: Option<ApprovalSessionChannel>,
}

pub struct ApprovalSessionChannel {
    pipe: NamedPipeServer,
}

impl ApprovalSessionChannel {
    pub async fn renew(&mut self) -> io::Result<TrustedUiSession> {
        timeout(FRAME_TIMEOUT, async {
            self.pipe
                .write_all(b"{\"command\":\"renew_approval_session\"}\n")
                .await?;
            read_session(&mut self.pipe).await
        })
        .await
        .map_err(|_| io::Error::new(io::ErrorKind::TimedOut, "session renewal timeout"))?
    }
}

pub struct BootstrapServer {
    pipe: NamedPipeServer,
    pipe_name: String,
    proof: [u8; 32],
    instance_id: String,
    nonce: String,
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|v| format!("{v:02x}")).collect()
}

impl BootstrapServer {
    pub fn new() -> io::Result<Self> {
        let mut name_bytes = [0_u8; 16];
        let mut proof = [0_u8; 32];
        let mut nonce_bytes = [0_u8; 32];
        secure_random(&mut name_bytes)?;
        secure_random(&mut proof)?;
        secure_random(&mut nonce_bytes)?;
        let pipe_name = format!("openjarvis-bootstrap-{}", hex(&name_bytes));
        let pipe = create_secure_pipe(&format!(r"\\.\pipe\{pipe_name}"))?;
        Ok(Self {
            pipe,
            pipe_name,
            proof,
            instance_id: hex(&name_bytes),
            nonce: hex(&nonce_bytes),
        })
    }

    pub fn pipe_name(&self) -> &str {
        &self.pipe_name
    }

    pub async fn authenticate(
        mut self,
        child: &mut tokio::process::Child,
    ) -> io::Result<BootstrappedApproval> {
        let expected_pid = child
            .id()
            .ok_or_else(|| io::Error::other("child PID unavailable"))?;
        let mut stdin = child
            .stdin
            .take()
            .ok_or_else(|| io::Error::other("child stdin unavailable"))?;
        timeout(FRAME_TIMEOUT, async {
            stdin.write_all(&self.proof).await?;
            stdin.shutdown().await
        })
        .await
        .map_err(|_| io::Error::new(io::ErrorKind::TimedOut, "bootstrap stdin timeout"))??;
        drop(stdin);

        tokio::select! {
            connected = timeout(CONNECT_TIMEOUT, self.pipe.connect()) => {
                connected.map_err(|_| {
                    io::Error::new(io::ErrorKind::TimedOut, "bootstrap connect timeout (30s)")
                })??;
            }
            exited = child.wait() => {
                return Err(io::Error::other(format!(
                    "bootstrap child exited before connecting: {}", exited?
                )));
            }
        }
        let mut client_pid = 0_u32;
        // Validate that the pipe client is the child Rust started or one of its
        // descendants. `uv` and venv launchers legitimately exec a Python
        // descendant; an unrelated same-user process is still rejected.
        let ok = unsafe {
            GetNamedPipeClientProcessId(self.pipe.as_raw_handle() as isize, &mut client_pid)
        };
        if ok == 0 || !is_descendant_process(expected_pid, client_pid) {
            return Err(io::Error::new(
                io::ErrorKind::PermissionDenied,
                format!(
                    "unexpected bootstrap pipe client (root PID {expected_pid}, got {client_pid})"
                ),
            ));
        }
        let challenge = format!(
            "{{\"version\":{VERSION},\"instance_id\":\"{}\",\"nonce\":\"{}\",\"session_renewal\":true}}\n",
            self.instance_id, self.nonce
        );
        self.pipe.write_all(challenge.as_bytes()).await?;
        let response = timeout(FRAME_TIMEOUT, read_frame(&mut self.pipe))
            .await
            .map_err(|_| io::Error::new(io::ErrorKind::TimedOut, "bootstrap proof timeout"))??;
        let response: serde_json::Value = serde_json::from_slice(&response).map_err(|_| {
            io::Error::new(io::ErrorKind::InvalidData, "invalid bootstrap response")
        })?;
        let payload = format!("{VERSION}:{}:{}", self.instance_id, self.nonce);
        let expected = hex(&hmac_sha256(&self.proof, payload.as_bytes()));
        if response.get("version").and_then(|v| v.as_u64()) != Some(VERSION.into())
            || response.get("instance_id").and_then(|v| v.as_str()) != Some(&self.instance_id)
            || response.get("response").and_then(|v| v.as_str()) != Some(expected.as_str())
        {
            return Err(io::Error::new(
                io::ErrorKind::PermissionDenied,
                "bootstrap proof rejected",
            ));
        }
        self.pipe.write_all(b"{\"accepted\":true}\n").await?;
        let session = timeout(SESSION_TIMEOUT, read_session(&mut self.pipe))
            .await
            .map_err(|_| io::Error::new(io::ErrorKind::TimedOut, "bootstrap session timeout"))??;
        let renewal = (response.get("session_renewal").and_then(|v| v.as_bool()) == Some(true))
            .then_some(ApprovalSessionChannel { pipe: self.pipe });
        Ok(BootstrappedApproval { session, renewal })
    }
}

// Compact, dependency-free SHA-256/HMAC implementation.  It is kept here so
// the desktop bootstrap does not require downloading a crate at first launch.
fn sha256(input: &[u8]) -> [u8; 32] {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4,
        0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe,
        0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f,
        0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
        0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc,
        0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
        0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116,
        0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7,
        0xc67178f2,
    ];
    let mut data = input.to_vec();
    let bit_len = (data.len() as u64) * 8;
    data.push(0x80);
    while (data.len() + 8) % 64 != 0 {
        data.push(0);
    }
    data.extend_from_slice(&bit_len.to_be_bytes());
    let mut h = [
        0x6a09e667u32,
        0xbb67ae85,
        0x3c6ef372,
        0xa54ff53a,
        0x510e527f,
        0x9b05688c,
        0x1f83d9ab,
        0x5be0cd19,
    ];
    for chunk in data.chunks_exact(64) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes(chunk[i * 4..i * 4 + 4].try_into().unwrap());
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16]
                .wrapping_add(s0)
                .wrapping_add(w[i - 7])
                .wrapping_add(s1);
        }
        let (mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh) =
            (h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ (!e & g);
            let t1 = hh
                .wrapping_add(s1)
                .wrapping_add(ch)
                .wrapping_add(K[i])
                .wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }
        h[0] = h[0].wrapping_add(a);
        h[1] = h[1].wrapping_add(b);
        h[2] = h[2].wrapping_add(c);
        h[3] = h[3].wrapping_add(d);
        h[4] = h[4].wrapping_add(e);
        h[5] = h[5].wrapping_add(f);
        h[6] = h[6].wrapping_add(g);
        h[7] = h[7].wrapping_add(hh);
    }
    let mut out = [0u8; 32];
    for (i, value) in h.iter().enumerate() {
        out[i * 4..i * 4 + 4].copy_from_slice(&value.to_be_bytes());
    }
    out
}
fn hmac_sha256(key: &[u8], data: &[u8]) -> [u8; 32] {
    let mut block = [0u8; 64];
    if key.len() > 64 {
        block[..32].copy_from_slice(&sha256(key));
    } else {
        block[..key.len()].copy_from_slice(key);
    }
    let mut inner = Vec::with_capacity(64 + data.len());
    inner.extend(block.iter().map(|v| v ^ 0x36));
    inner.extend_from_slice(data);
    let inner_hash = sha256(&inner);
    let mut outer = Vec::with_capacity(96);
    outer.extend(block.iter().map(|v| v ^ 0x5c));
    outer.extend_from_slice(&inner_hash);
    sha256(&outer)
}

impl<'de> serde::Deserialize<'de> for TrustedUiSession {
    fn deserialize<D: serde::Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        #[derive(serde::Deserialize)]
        struct Wire {
            session_id: String,
            token: String,
            csrf: String,
        }
        let wire = Wire::deserialize(deserializer)?;
        Ok(Self {
            session_id: wire.session_id,
            token: wire.token,
            csrf: wire.csrf,
        })
    }
}

async fn read_frame(pipe: &mut NamedPipeServer) -> io::Result<Vec<u8>> {
    let mut out = Vec::new();
    loop {
        let mut byte = [0_u8; 1];
        pipe.read_exact(&mut byte).await?;
        if byte[0] == b'\n' {
            return Ok(out);
        }
        out.push(byte[0]);
        if out.len() > MAX_FRAME {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "bootstrap frame too large",
            ));
        }
    }
}

async fn read_session(pipe: &mut NamedPipeServer) -> io::Result<TrustedUiSession> {
    let raw = read_frame(pipe).await?;
    let session: TrustedUiSession = serde_json::from_slice(&raw)
        .map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "invalid trusted session frame"))?;
    if session.session_id.is_empty() || session.token.is_empty() || session.csrf.is_empty() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "incomplete trusted session",
        ));
    }
    Ok(session)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::process::Stdio;

    fn python() -> PathBuf {
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../..")
            .join(".venv/Scripts/python.exe")
    }

    fn source_root() -> PathBuf {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../src")
    }

    #[tokio::test]
    async fn windows_pipe_handshake_with_delayed_real_python_child() {
        let bootstrap = BootstrapServer::new().expect("secure named pipe");
        let child_script = r#"
import sys, time
time.sleep(5.5)
from openjarvis.security.desktop_bootstrap import complete_from_inherited_stdin, send_trusted_session
stream = complete_from_inherited_stdin(sys.argv[1])
time.sleep(5.5)
send_trusted_session(stream, session_id="test-session", token="test-token", csrf="test-csrf")
stream.close()
"#;
        let mut child = tokio::process::Command::new(python())
            .arg("-c")
            .arg(child_script)
            .arg(bootstrap.pipe_name())
            .env("PYTHONPATH", source_root())
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::piped())
            .spawn()
            .expect("start isolated Python child");

        let session = bootstrap
            .authenticate(&mut child)
            .await
            .expect("real Rust-Python bootstrap handshake")
            .session;
        assert_eq!(session.session_id, "test-session");
        assert_eq!(session.token, "test-token");
        assert_eq!(session.csrf, "test-csrf");
        let status = timeout(FRAME_TIMEOUT, child.wait())
            .await
            .expect("child exit timeout")
            .expect("child wait failed");
        assert!(
            status.success(),
            "Python child exited unsuccessfully: {status}"
        );
    }

    #[tokio::test]
    async fn expired_session_rotates_on_the_existing_windows_pipe() {
        let bootstrap = BootstrapServer::new().expect("secure named pipe");
        let child_script = r#"
import sys
from openjarvis.security.desktop_bootstrap import (
    open_bootstrap_connection, send_trusted_session, start_session_renewal,
)
from openjarvis.security.personal import TrustedUISessionManager

class ObservedSessionManager(TrustedUISessionManager):
    current = None

    def issue_for_desktop(self, user_id):
        self.current = super().issue_for_desktop(user_id)
        return self.current

stream, supported = open_bootstrap_connection(sys.argv[1], allow_renewal=True)
assert supported
manager = ObservedSessionManager(ttl_seconds=0.15)
first = manager.issue_for_desktop("test-user")
send_trusted_session(stream, session_id=first.id, token=first.token, csrf=first.csrf_token)
worker = start_session_renewal(stream, manager, first)
worker.join(timeout=8)
assert not worker.is_alive() and manager.current.id != first.id
assert not manager._sessions
"#;
        let mut child = tokio::process::Command::new(python())
            .arg("-c")
            .arg(child_script)
            .arg(bootstrap.pipe_name())
            .env("PYTHONPATH", source_root())
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::inherit())
            .kill_on_drop(true)
            .spawn()
            .expect("start isolated Python child");
        let BootstrappedApproval { session, renewal } = bootstrap
            .authenticate(&mut child)
            .await
            .expect("authenticate Python before renewal");
        let mut renewal = renewal.expect("negotiate session renewal");
        tokio::time::sleep(Duration::from_millis(200)).await;
        let replacement = renewal.renew().await.expect("renew over the same pipe");
        assert!(replacement.session_id != session.session_id);
        assert!(replacement.token != session.token && replacement.csrf != session.csrf);
        drop(renewal);
        let status = timeout(FRAME_TIMEOUT, child.wait())
            .await
            .expect("child exit timeout")
            .expect("child wait failed");
        assert!(status.success());
    }

    #[tokio::test]
    async fn forged_proof_is_rejected_by_real_pipe_parent() {
        let bootstrap = BootstrapServer::new().expect("secure named pipe");
        let child_script = r#"
import json, sys
from openjarvis.security.desktop_bootstrap import _open_windows_pipe
proof = sys.stdin.buffer.read(32)
stream = _open_windows_pipe(sys.argv[1])
challenge = json.loads(stream.readline())
stream.write(json.dumps({"version": 1, "instance_id": challenge["instance_id"], "response": "0" * 64}).encode() + b"\n")
stream.close()
"#;
        let mut child = tokio::process::Command::new(python())
            .arg("-c")
            .arg(child_script)
            .arg(bootstrap.pipe_name())
            .env("PYTHONPATH", source_root())
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .expect("start isolated Python child");
        let error = bootstrap
            .authenticate(&mut child)
            .await
            .err()
            .expect("forged proof denied");
        assert_eq!(error.kind(), io::ErrorKind::PermissionDenied);
        let _ = timeout(FRAME_TIMEOUT, child.wait()).await;
    }
}
