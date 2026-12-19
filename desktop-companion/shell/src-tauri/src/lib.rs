use serde::Serialize;
use std::fs::OpenOptions;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Component, Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{mpsc, Arc, Mutex};
use std::thread;
use std::time::Duration;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, PhysicalPosition, PhysicalSize, Position, RunEvent, Size, State, WindowEvent};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;
const SERVICE_START_TIMEOUT: Duration = Duration::from_secs(30);
const MAIN_WINDOW_LABEL: &str = "main";
const PILL_WINDOW_LABEL: &str = "pill";
const MAIN_WINDOW_TITLE: &str = "PocketHID Desktop";
const PILL_DEFAULT_WIDTH: f64 = 390.0;
const PILL_DEFAULT_HEIGHT: f64 = 52.0;
const PILL_MARGIN_LOGICAL: f64 = 16.0;

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ServiceInfo {
    pub port: Option<u16>,
    pub token: String,
    pub version: String,
    pub error: Option<String>,
    pub log_dir: String,
    pub log_path: String,
}

struct ServiceState {
    port: Option<u16>,
    token: String,
    version: String,
    error: Option<String>,
    log_dir: String,
    log_path: String,
    child: Option<Child>,
}

impl ServiceState {
    fn snapshot(&self) -> ServiceInfo {
        ServiceInfo {
            port: self.port,
            token: self.token.clone(),
            version: self.version.clone(),
            error: self.error.clone(),
            log_dir: self.log_dir.clone(),
            log_path: self.log_path.clone(),
        }
    }
}

struct AppState {
    service: Arc<Mutex<ServiceState>>,
    pill_dock: Mutex<PillDock>,
    tray_dock_item: Mutex<Option<MenuItem<tauri::Wry>>>,
    quitting: AtomicBool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum PillDock {
    BottomRight,
    TaskbarLeft,
}

impl PillDock {
    fn as_str(self) -> &'static str {
        match self {
            PillDock::BottomRight => "bottom_right",
            PillDock::TaskbarLeft => "taskbar_left",
        }
    }

    fn from_str_lossy(raw: &str) -> Self {
        match raw.trim().to_ascii_lowercase().as_str() {
            "taskbar_left" | "bottom_left" => PillDock::TaskbarLeft,
            _ => PillDock::BottomRight,
        }
    }

    fn toggled(self) -> Self {
        match self {
            PillDock::BottomRight => PillDock::TaskbarLeft,
            PillDock::TaskbarLeft => PillDock::BottomRight,
        }
    }

    fn tray_label(self) -> &'static str {
        match self {
            PillDock::BottomRight => "Ghim góc trái Taskbar",
            PillDock::TaskbarLeft => "Về góc phải nổi",
        }
    }
}

fn pill_dock_config_path() -> PathBuf {
    let (log_dir, _) = resolve_log_paths();
    log_dir.join("pill_dock.txt")
}

fn load_pill_dock() -> PillDock {
    let path = pill_dock_config_path();
    match std::fs::read_to_string(path) {
        Ok(content) => PillDock::from_str_lossy(&content),
        Err(_) => PillDock::BottomRight,
    }
}

fn save_pill_dock(dock: PillDock) {
    let path = pill_dock_config_path();
    if let Some(parent) = path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    let _ = std::fs::write(path, dock.as_str());
}

#[cfg(windows)]
mod win32 {
    use std::ffi::c_void;
    use std::iter;
    use std::os::windows::ffi::OsStrExt;
    use std::path::Path;
    use std::ptr;

    pub const GWL_EXSTYLE: i32 = -20;
    pub const WS_EX_TOOLWINDOW: isize = 0x0000_0080;
    pub const WS_EX_NOACTIVATE: isize = 0x0800_0000;

    pub const SWP_NOSIZE: u32 = 0x0001;
    pub const SWP_NOMOVE: u32 = 0x0002;
    pub const SWP_NOZORDER: u32 = 0x0004;
    pub const SWP_NOACTIVATE: u32 = 0x0010;
    pub const SWP_FRAMECHANGED: u32 = 0x0020;

    pub const HWND_TOPMOST: isize = -1;
    pub const SW_SHOWNOACTIVATE: i32 = 4;
    pub const SW_SHOWNORMAL: i32 = 1;
    pub const SW_RESTORE: i32 = 9;

    const BCRYPT_USE_SYSTEM_PREFERRED_RNG: u32 = 0x0000_0002;
    const ERROR_ALREADY_EXISTS: u32 = 183;

    #[link(name = "bcrypt")]
    extern "system" {
        fn BCryptGenRandom(
            h_algorithm: *mut c_void,
            pb_buffer: *mut u8,
            cb_buffer: u32,
            dw_flags: u32,
        ) -> i32;
    }

    #[link(name = "kernel32")]
    extern "system" {
        fn CreateMutexW(
            lp_mutex_attributes: *mut c_void,
            b_initial_owner: i32,
            lp_name: *const u16,
        ) -> *mut c_void;
        fn GetLastError() -> u32;
        fn CloseHandle(h_object: *mut c_void) -> i32;
    }

    #[repr(C)]
    #[derive(Default, Clone, Copy)]
    pub struct RECT {
        pub left: i32,
        pub top: i32,
        pub right: i32,
        pub bottom: i32,
    }

    #[link(name = "user32")]
    extern "system" {
        fn FindWindowW(lp_class_name: *const u16, lp_window_name: *const u16) -> *mut c_void;
        fn GetWindowRect(hwnd: *mut c_void, lp_rect: *mut RECT) -> i32;
        fn ShowWindow(hwnd: *mut c_void, n_cmd_show: i32) -> i32;
        fn SetForegroundWindow(hwnd: *mut c_void) -> i32;
        fn GetWindowLongPtrW(hwnd: *mut c_void, n_index: i32) -> isize;
        fn SetWindowLongPtrW(hwnd: *mut c_void, n_index: i32, dw_new_long: isize) -> isize;
        fn SetWindowPos(
            hwnd: *mut c_void,
            hwnd_insert_after: *mut c_void,
            x: i32,
            y: i32,
            cx: i32,
            cy: i32,
            u_flags: u32,
        ) -> i32;
    }

    #[link(name = "shell32")]
    extern "system" {
        fn ShellExecuteW(
            hwnd: *mut c_void,
            lp_operation: *const u16,
            lp_file: *const u16,
            lp_parameters: *const u16,
            lp_directory: *const u16,
            n_show_cmd: i32,
        ) -> isize;
    }

    fn to_wide_null(s: &str) -> Vec<u16> {
        s.encode_utf16().chain(iter::once(0)).collect()
    }

    fn path_to_wide_null(p: &Path) -> Vec<u16> {
        p.as_os_str().encode_wide().chain(iter::once(0)).collect()
    }

    pub struct SingleInstanceGuard {
        handle: *mut c_void,
    }

    impl Drop for SingleInstanceGuard {
        fn drop(&mut self) {
            if !self.handle.is_null() {
                unsafe {
                    CloseHandle(self.handle);
                }
            }
        }
    }

    pub fn acquire_single_instance(mutex_name: &str, existing_window_title: &str) -> Option<SingleInstanceGuard> {
        let name = to_wide_null(mutex_name);
        let handle = unsafe { CreateMutexW(ptr::null_mut(), 0, name.as_ptr()) };
        if handle.is_null() {
            // Do not block startup if mutex creation unexpectedly fails.
            return Some(SingleInstanceGuard { handle });
        }
        let err = unsafe { GetLastError() };
        if err == ERROR_ALREADY_EXISTS {
            let title = to_wide_null(existing_window_title);
            let hwnd = unsafe { FindWindowW(ptr::null(), title.as_ptr()) };
            if !hwnd.is_null() {
                unsafe {
                    ShowWindow(hwnd, SW_RESTORE);
                    SetForegroundWindow(hwnd);
                }
            }
            unsafe {
                CloseHandle(handle);
            }
            return None;
        }
        Some(SingleInstanceGuard { handle })
    }

    pub fn fill_random_bytes(buf: &mut [u8]) -> Result<(), String> {
        let status = unsafe {
            BCryptGenRandom(
                ptr::null_mut(),
                buf.as_mut_ptr(),
                buf.len() as u32,
                BCRYPT_USE_SYSTEM_PREFERRED_RNG,
            )
        };
        if status == 0 {
            Ok(())
        } else {
            Err(format!("BCryptGenRandom failed with NTSTATUS 0x{status:08x}"))
        }
    }

    pub fn apply_pill_noactivate_styles(hwnd_raw: *mut c_void) {
        if hwnd_raw.is_null() {
            return;
        }
        unsafe {
            let ex_style = GetWindowLongPtrW(hwnd_raw, GWL_EXSTYLE);
            let desired = ex_style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW;
            if desired != ex_style {
                SetWindowLongPtrW(hwnd_raw, GWL_EXSTYLE, desired);
            }
            SetWindowPos(
                hwnd_raw,
                HWND_TOPMOST as *mut c_void,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            );
        }
    }

    pub fn keep_pill_topmost(hwnd_raw: *mut c_void) {
        if hwnd_raw.is_null() {
            return;
        }
        unsafe {
            SetWindowPos(
                hwnd_raw,
                HWND_TOPMOST as *mut c_void,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            );
        }
    }

    pub fn show_pill_noactivate(hwnd_raw: *mut c_void) {
        if hwnd_raw.is_null() {
            return;
        }
        unsafe {
            let ex_style = GetWindowLongPtrW(hwnd_raw, GWL_EXSTYLE);
            let desired = ex_style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW;
            if desired != ex_style {
                SetWindowLongPtrW(hwnd_raw, GWL_EXSTYLE, desired);
            }
            ShowWindow(hwnd_raw, SW_SHOWNOACTIVATE);
            SetWindowPos(
                hwnd_raw,
                HWND_TOPMOST as *mut c_void,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            );
        }
    }

    pub fn get_taskbar_rect() -> Option<(i32, i32, i32, i32)> {
        let class_name = to_wide_null("Shell_TrayWnd");
        let hwnd = unsafe { FindWindowW(class_name.as_ptr(), ptr::null()) };
        if hwnd.is_null() {
            return None;
        }
        let mut rect = RECT::default();
        let ok = unsafe { GetWindowRect(hwnd, &mut rect) };
        if ok != 0 && rect.right > rect.left && rect.bottom > rect.top {
            Some((rect.left, rect.top, rect.right, rect.bottom))
        } else {
            None
        }
    }

    pub fn shell_open_path(path: &Path) -> Result<(), String> {
        let verb = to_wide_null("open");
        let target = path_to_wide_null(path);
        let rc = unsafe {
            ShellExecuteW(
                ptr::null_mut(),
                verb.as_ptr(),
                target.as_ptr(),
                ptr::null(),
                ptr::null(),
                SW_SHOWNORMAL,
            )
        };
        if rc > 32 {
            Ok(())
        } else {
            Err(format!("Không thể mở đường dẫn (ShellExecuteW code {rc})"))
        }
    }
}

fn generate_hex_token_256() -> Result<String, String> {
    let mut bytes = [0u8; 32];
    #[cfg(windows)]
    {
        win32::fill_random_bytes(&mut bytes)?;
    }
    #[cfg(not(windows))]
    {
        let mut f = std::fs::File::open("/dev/urandom")
            .map_err(|e| format!("Failed to open /dev/urandom: {e}"))?;
        f.read_exact(&mut bytes)
            .map_err(|e| format!("Failed to read /dev/urandom: {e}"))?;
    }
    let mut out = String::with_capacity(64);
    for b in bytes {
        use std::fmt::Write;
        let _ = write!(&mut out, "{b:02x}");
    }
    Ok(out)
}

fn resolve_log_paths() -> (PathBuf, PathBuf) {
    let home = std::env::var_os("USERPROFILE")
        .or_else(|| std::env::var_os("HOME"))
        .map(PathBuf::from)
        .unwrap_or_else(std::env::temp_dir);
    let log_dir = home.join(".pockethid");
    let log_path = log_dir.join("desktop.log");
    (log_dir, log_path)
}

fn append_log_line(log_path: &Path, line: &str) {
    if let Some(parent) = log_path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    if let Ok(mut file) = OpenOptions::new().create(true).append(true).open(log_path) {
        let _ = writeln!(file, "[shell] {line}");
    }
}

fn parse_command_line(raw: &str) -> Vec<String> {
    let mut args = Vec::new();
    let mut current = String::new();
    let mut in_quotes = false;
    let mut chars = raw.chars().peekable();
    while let Some(ch) = chars.next() {
        match ch {
            '"' => {
                in_quotes = !in_quotes;
            }
            c if c.is_whitespace() && !in_quotes => {
                if !current.is_empty() {
                    args.push(std::mem::take(&mut current));
                }
            }
            other => current.push(other),
        }
    }
    if !current.is_empty() {
        args.push(current);
    }
    args
}

struct ServiceCommandSpec {
    program: PathBuf,
    prefix_args: Vec<String>,
}

fn locate_service_command(app: &AppHandle) -> Result<ServiceCommandSpec, String> {
    // 1. Bundled service inside installed Tauri resource directory.
    if let Ok(resource_dir) = app.path().resource_dir() {
        let bundled = resource_dir.join("service").join("PocketHID-Service.exe");
        if bundled.is_file() {
            return Ok(ServiceCommandSpec {
                program: bundled,
                prefix_args: Vec::new(),
            });
        }
    }

    // 2. Developer override via environment variable.
    if let Ok(raw_cmd) = std::env::var("POCKETHID_SERVICE_CMD") {
        let trimmed = raw_cmd.trim();
        if !trimmed.is_empty() {
            // Treat directly as a single executable path if it exists verbatim (handles paths with spaces).
            let direct = PathBuf::from(trimmed);
            if direct.is_file() {
                return Ok(ServiceCommandSpec {
                    program: direct,
                    prefix_args: Vec::new(),
                });
            }
            let parts = parse_command_line(trimmed);
            if let Some((prog, rest)) = parts.split_first() {
                return Ok(ServiceCommandSpec {
                    program: PathBuf::from(prog),
                    prefix_args: rest.to_vec(),
                });
            }
        }
    }

    // 3. Relative dev/build fallback: ../../dist/PocketHID-Service/PocketHID-Service.exe
    let rel = PathBuf::from("../../dist/PocketHID-Service/PocketHID-Service.exe");
    if rel.is_file() {
        return Ok(ServiceCommandSpec {
            program: rel,
            prefix_args: Vec::new(),
        });
    }

    // Also resolve relative to executable location when launched directly from target/{debug,release}.
    if let Ok(exe_path) = std::env::current_exe() {
        if let Some(exe_dir) = exe_path.parent() {
            let candidates = [
                exe_dir.join("service").join("PocketHID-Service.exe"),
                exe_dir.join("..").join("..").join("dist").join("PocketHID-Service").join("PocketHID-Service.exe"),
                exe_dir.join("..").join("..").join("..").join("..").join("dist").join("PocketHID-Service").join("PocketHID-Service.exe"),
            ];
            for cand in candidates {
                if cand.is_file() {
                    return Ok(ServiceCommandSpec {
                        program: cand,
                        prefix_args: Vec::new(),
                    });
                }
            }
        }
    }

    Err(
        "Không tìm thấy PocketHID-Service.exe (đã kiểm tra resource_dir/service, POCKETHID_SERVICE_CMD, và ../../dist/PocketHID-Service/PocketHID-Service.exe)."
            .to_string(),
    )
}

fn spawn_service(app: &AppHandle, state: &Arc<Mutex<ServiceState>>) {
    let (token, log_path) = {
        let guard = match state.lock() {
            Ok(g) => g,
            Err(_) => return,
        };
        (guard.token.clone(), PathBuf::from(&guard.log_path))
    };

    if token.is_empty() {
        return;
    }

    let spec = match locate_service_command(app) {
        Ok(s) => s,
        Err(err) => {
            append_log_line(&log_path, &err);
            if let Ok(mut guard) = state.lock() {
                guard.error = Some(err);
            }
            return;
        }
    };

    append_log_line(&log_path, &format!("Starting service: {}", spec.program.display()));

    let mut cmd = Command::new(&spec.program);
    cmd.args(&spec.prefix_args)
        .args(["--service", "--port", "0", "--token", &token])
        .env("PYTHONUNBUFFERED", "1")
        .env("PYTHONIOENCODING", "utf-8")
        .stdin(Stdio::piped()) // Kept open as a deadman switch for the child process.
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    #[cfg(windows)]
    {
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(err) => {
            let msg = format!("Không thể khởi chạy dịch vụ nền ({}): {err}", spec.program.display());
            append_log_line(&log_path, &msg);
            if let Ok(mut guard) = state.lock() {
                guard.error = Some(msg);
            }
            return;
        }
    };

    let stdout = child.stdout.take();
    let stderr = child.stderr.take();

    if let Ok(mut guard) = state.lock() {
        guard.child = Some(child);
    }

    // Drain stderr into desktop.log so the child never blocks on a full pipe buffer.
    if let Some(stderr_pipe) = stderr {
        let stderr_log = log_path.clone();
        thread::spawn(move || {
            let reader = BufReader::new(stderr_pipe);
            for line in reader.lines().map_while(Result::ok) {
                if !line.trim().is_empty() {
                    append_log_line(&stderr_log, &format!("stderr: {line}"));
                }
            }
        });
    }

    let (tx, rx) = mpsc::channel::<Result<u16, String>>();

    if let Some(stdout_pipe) = stdout {
        let stdout_log = log_path.clone();
        thread::spawn(move || {
            let reader = BufReader::new(stdout_pipe);
            let mut reported = false;
            for line in reader.lines().map_while(Result::ok) {
                let trimmed = line.trim();
                if !reported {
                    if let Some(port_str) = trimmed.strip_prefix("PORT=") {
                        match port_str.trim().parse::<u16>() {
                            Ok(port) if port > 0 => {
                                reported = true;
                                let _ = tx.send(Ok(port));
                                continue;
                            }
                            _ => {
                                reported = true;
                                let _ = tx.send(Err(format!("Cổng dịch vụ không hợp lệ: {trimmed}")));
                                continue;
                            }
                        }
                    }
                }
                if !trimmed.is_empty() {
                    append_log_line(&stdout_log, &format!("stdout: {trimmed}"));
                }
            }
            if !reported {
                let _ = tx.send(Err(
                    "Dịch vụ nền đã thoát trước khi báo cổng (PORT=<n>).".to_string(),
                ));
            }
        });
    } else {
        let _ = tx.send(Err("Không mở được luồng stdout của dịch vụ nền.".to_string()));
    }

    let state_waiter = Arc::clone(state);
    thread::spawn(move || {
        match rx.recv_timeout(SERVICE_START_TIMEOUT) {
            Ok(Ok(port)) => {
                append_log_line(&log_path, &format!("Service ready on 127.0.0.1:{port}"));
                if let Ok(mut guard) = state_waiter.lock() {
                    guard.port = Some(port);
                    guard.error = None;
                }
            }
            Ok(Err(err)) => {
                append_log_line(&log_path, &err);
                if let Ok(mut guard) = state_waiter.lock() {
                    guard.port = None;
                    guard.error = Some(err);
                }
            }
            Err(mpsc::RecvTimeoutError::Timeout) => {
                let msg = format!(
                    "Dịch vụ nền không phản hồi sau {} giây. Kiểm tra nhật ký tại {}",
                    SERVICE_START_TIMEOUT.as_secs(),
                    log_path.display()
                );
                append_log_line(&log_path, &msg);
                if let Ok(mut guard) = state_waiter.lock() {
                    guard.port = None;
                    guard.error = Some(msg);
                }
                shutdown_service(&state_waiter);
            }
            Err(mpsc::RecvTimeoutError::Disconnected) => {
                let msg = "Mất kết nối với luồng khởi động dịch vụ nền.".to_string();
                append_log_line(&log_path, &msg);
                if let Ok(mut guard) = state_waiter.lock() {
                    guard.port = None;
                    guard.error = Some(msg);
                }
            }
        }
    });
}

fn shutdown_service(state: &Arc<Mutex<ServiceState>>) {
    let child_opt = match state.lock() {
        Ok(mut guard) => {
            guard.port = None;
            guard.child.take()
        }
        Err(_) => None,
    };

    let Some(mut child) = child_opt else {
        return;
    };

    // Close stdin first to trigger the child's deadman switch cleanly.
    drop(child.stdin.take());
    let pid = child.id();

    let mut exited = false;
    for _ in 0..6 {
        if let Ok(Some(_)) = child.try_wait() {
            exited = true;
            break;
        }
        thread::sleep(Duration::from_millis(50));
    }

    if !exited {
        #[cfg(windows)]
        {
            let mut tk = Command::new("taskkill");
            tk.args(["/F", "/T", "/PID", &pid.to_string()])
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .creation_flags(CREATE_NO_WINDOW);
            let _ = tk.status();
        }
        let _ = child.kill();
        let _ = child.wait();
    }
}

fn send_local_action(state: &Arc<Mutex<ServiceState>>, path: &'static str) {
    let (port_opt, token) = match state.lock() {
        Ok(guard) => (guard.port, guard.token.clone()),
        Err(_) => return,
    };
    let Some(port) = port_opt else {
        return;
    };
    thread::spawn(move || {
        let addr = SocketAddr::from(([127, 0, 0, 1], port));
        let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_secs(2)) else {
            return;
        };
        let _ = stream.set_read_timeout(Some(Duration::from_secs(3)));
        let _ = stream.set_write_timeout(Some(Duration::from_secs(2)));
        let req = format!(
            "POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nX-PocketHID-Service-Token: {token}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
        );
        if stream.write_all(req.as_bytes()).is_ok() {
            let _ = stream.flush();
            let mut buf = [0u8; 256];
            let _ = stream.read(&mut buf);
        }
    });
}

fn show_hub_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(MAIN_WINDOW_LABEL) {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn hide_hub_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(MAIN_WINDOW_LABEL) {
        let _ = window.hide();
    }
}

fn position_pill(app: &AppHandle, dock: PillDock) {
    let Some(pill) = app.get_webview_window(PILL_WINDOW_LABEL) else {
        return;
    };
    let Ok(Some(monitor)) = app.primary_monitor() else {
        return;
    };
    let work = monitor.work_area();
    let scale = monitor.scale_factor();
    let pill_size = pill.outer_size().unwrap_or_else(|_| {
        PhysicalSize::new(
            (PILL_DEFAULT_WIDTH * scale).round() as u32,
            (PILL_DEFAULT_HEIGHT * scale).round() as u32,
        )
    });
    let margin = (PILL_MARGIN_LOGICAL * scale).round() as i32;

    let (x, y, target_h) = match dock {
        PillDock::BottomRight => {
            let h = (PILL_DEFAULT_HEIGHT * scale).round() as i32;
            (
                work.position.x + work.size.width as i32 - pill_size.width as i32 - margin,
                work.position.y + work.size.height as i32 - h - margin,
                h,
            )
        }
        PillDock::TaskbarLeft => {
            #[cfg(windows)]
            {
                if let Some((tb_left, tb_top, tb_right, tb_bottom)) = win32::get_taskbar_rect() {
                    let tb_w = tb_right - tb_left;
                    let tb_h = tb_bottom - tb_top;
                    if tb_w > tb_h && tb_h >= 24 {
                        let edge_pad = (6.0 * scale).round() as i32;
                        let inset = (4.0 * scale).round() as i32;
                        let h = (tb_h - inset).max(32).min((PILL_DEFAULT_HEIGHT * scale).round() as i32);
                        let px = tb_left + edge_pad;
                        let py = tb_top + ((tb_h - h) / 2).max(0);
                        (px, py, h)
                    } else {
                        let h = (PILL_DEFAULT_HEIGHT * scale).round() as i32;
                        (
                            work.position.x + margin,
                            work.position.y + work.size.height as i32 - h - margin,
                            h,
                        )
                    }
                } else {
                    let h = (PILL_DEFAULT_HEIGHT * scale).round() as i32;
                    (
                        work.position.x + margin,
                        work.position.y + work.size.height as i32 - h - margin,
                        h,
                    )
                }
            }
            #[cfg(not(windows))]
            {
                let h = (PILL_DEFAULT_HEIGHT * scale).round() as i32;
                (
                    work.position.x + margin,
                    work.position.y + work.size.height as i32 - h - margin,
                    h,
                )
            }
        }
    };

    if pill_size.height as i32 != target_h {
        let _ = pill.set_size(Size::Physical(PhysicalSize::new(
            pill_size.width,
            target_h as u32,
        )));
    }
    let _ = pill.set_position(Position::Physical(PhysicalPosition::new(x, y)));
    configure_pill_non_activating(app);
}

fn start_pill_taskbar_watchdog(app: AppHandle) {
    #[cfg(windows)]
    {
        thread::spawn(move || loop {
            thread::sleep(Duration::from_millis(400));
            let state = app.state::<AppState>();
            if state.quitting.load(Ordering::SeqCst) {
                break;
            }
            let dock = state
                .pill_dock
                .lock()
                .map(|g| *g)
                .unwrap_or(PillDock::BottomRight);
            if dock != PillDock::TaskbarLeft {
                continue;
            }
            let Some(pill) = app.get_webview_window(PILL_WINDOW_LABEL) else {
                continue;
            };
            if !pill.is_visible().unwrap_or(false) {
                continue;
            }
            if let Ok(hwnd) = pill.hwnd() {
                win32::keep_pill_topmost(hwnd.0 as *mut std::ffi::c_void);
            }
        });
    }
    #[cfg(not(windows))]
    {
        let _ = app;
    }
}

fn apply_pill_dock(app: &AppHandle, dock: PillDock) {
    let state = app.state::<AppState>();
    if let Ok(mut guard) = state.pill_dock.lock() {
        *guard = dock;
    }
    if let Ok(guard) = state.tray_dock_item.lock() {
        if let Some(item) = guard.as_ref() {
            let _ = item.set_text(dock.tray_label());
        }
    }
    save_pill_dock(dock);
    position_pill(app, dock);
    show_pill_window(app);
    let _ = app.emit("pill-dock-changed", dock.as_str());
}

fn configure_pill_non_activating(app: &AppHandle) {
    let Some(pill) = app.get_webview_window(PILL_WINDOW_LABEL) else {
        return;
    };
    #[cfg(windows)]
    {
        if let Ok(hwnd) = pill.hwnd() {
            win32::apply_pill_noactivate_styles(hwnd.0 as *mut std::ffi::c_void);
        }
    }
    #[cfg(not(windows))]
    {
        let _ = pill;
    }
}

fn show_pill_window(app: &AppHandle) {
    let Some(pill) = app.get_webview_window(PILL_WINDOW_LABEL) else {
        return;
    };
    #[cfg(windows)]
    {
        if let Ok(hwnd) = pill.hwnd() {
            win32::show_pill_noactivate(hwnd.0 as *mut std::ffi::c_void);
            return;
        }
    }
    let _ = pill.show();
}

fn hide_pill_window(app: &AppHandle) {
    if let Some(pill) = app.get_webview_window(PILL_WINDOW_LABEL) {
        let _ = pill.hide();
    }
}

fn toggle_pill_window(app: &AppHandle) {
    let Some(pill) = app.get_webview_window(PILL_WINDOW_LABEL) else {
        return;
    };
    let visible = pill.is_visible().unwrap_or(false);
    if visible {
        hide_pill_window(app);
    } else {
        show_pill_window(app);
    }
}

fn strip_windows_verbatim_prefix(path: &Path) -> PathBuf {
    #[cfg(windows)]
    {
        let s = path.to_string_lossy();
        if let Some(rest) = s.strip_prefix(r"\\?\") {
            return PathBuf::from(rest);
        }
    }
    path.to_path_buf()
}

fn is_dangerous_extension(path: &Path) -> bool {
    let Some(ext) = path.extension().and_then(|e| e.to_str()) else {
        return false;
    };
    matches!(
        ext.to_ascii_lowercase().as_str(),
        "exe"
            | "bat"
            | "cmd"
            | "com"
            | "ps1"
            | "psm1"
            | "vbs"
            | "vbe"
            | "js"
            | "jse"
            | "wsf"
            | "wsh"
            | "hta"
            | "msi"
            | "msp"
            | "scr"
            | "pif"
            | "lnk"
            | "reg"
    )
}

fn is_drive_local_path(path: &Path) -> bool {
    #[cfg(windows)]
    {
        let mut comps = path.components();
        matches!(
            comps.next(),
            Some(Component::Prefix(p))
                if matches!(p.kind(), std::path::Prefix::Disk(_) | std::path::Prefix::VerbatimDisk(_))
        )
    }
    #[cfg(not(windows))]
    {
        path.is_absolute()
    }
}

fn setup_tray(app: &AppHandle) -> tauri::Result<()> {
    let toggle_record = MenuItem::with_id(app, "toggle_record", "Bật/Tắt Ghi âm", true, None::<&str>)?;
    let toggle_agent = MenuItem::with_id(app, "toggle_agent", "Ra lệnh Agent (⚡)", true, None::<&str>)?;
    let switch_source = MenuItem::with_id(app, "switch_source", "Đổi nhanh Mic (ĐT ↔ PC)", true, None::<&str>)?;
    let sep1 = PredefinedMenuItem::separator(app)?;
    let initial_dock = app
        .state::<AppState>()
        .pill_dock
        .lock()
        .map(|g| *g)
        .unwrap_or(PillDock::BottomRight);
    let open_hub = MenuItem::with_id(app, "show_hub", "Mở Trung tâm Cài đặt", true, None::<&str>)?;
    let toggle_pill = MenuItem::with_id(app, "toggle_pill", "Hiện/Ẩn thanh Mic nổi", true, None::<&str>)?;
    let toggle_pill_dock = MenuItem::with_id(
        app,
        "toggle_pill_dock",
        initial_dock.tray_label(),
        true,
        None::<&str>,
    )?;
    if let Ok(mut guard) = app.state::<AppState>().tray_dock_item.lock() {
        *guard = Some(toggle_pill_dock.clone());
    }
    let sep2 = PredefinedMenuItem::separator(app)?;
    let quit = MenuItem::with_id(app, "quit", "Thoát PocketHID", true, None::<&str>)?;

    let menu = Menu::with_items(
        app,
        &[
            &toggle_record,
            &toggle_agent,
            &switch_source,
            &sep1,
            &open_hub,
            &toggle_pill,
            &toggle_pill_dock,
            &sep2,
            &quit,
        ],
    )?;

    let mut builder = TrayIconBuilder::with_id("pockethid-tray")
        .menu(&menu)
        .tooltip(MAIN_WINDOW_TITLE)
        .show_menu_on_left_click(false)
        .on_menu_event(move |app, event| {
            let state = app.state::<AppState>();
            match event.id.as_ref() {
                "toggle_record" => send_local_action(&state.service, "/api/action/toggle-record"),
                "toggle_agent" => send_local_action(&state.service, "/api/action/toggle-agent"),
                "switch_source" => send_local_action(&state.service, "/api/action/switch-source"),
                "show_hub" => show_hub_window(app),
                "toggle_pill" => toggle_pill_window(app),
                "toggle_pill_dock" => {
                    let current = state
                        .pill_dock
                        .lock()
                        .map(|g| *g)
                        .unwrap_or(PillDock::BottomRight);
                    let next = current.toggled();
                    apply_pill_dock(app, next);
                }
                "quit" => {
                    state.quitting.store(true, Ordering::SeqCst);
                    shutdown_service(&state.service);
                    app.exit(0);
                }
                _ => {}
            }
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                show_hub_window(tray.app_handle());
            }
        });

    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }

    let _tray = builder.build(app)?;
    Ok(())
}

#[tauri::command]
fn get_service_info(state: State<'_, AppState>) -> ServiceInfo {
    match state.service.lock() {
        Ok(guard) => guard.snapshot(),
        Err(_) => {
            let (log_dir, log_path) = resolve_log_paths();
            ServiceInfo {
                port: None,
                token: String::new(),
                version: env!("CARGO_PKG_VERSION").to_string(),
                error: Some("Không thể đọc trạng thái dịch vụ nền.".to_string()),
                log_dir: log_dir.to_string_lossy().into_owned(),
                log_path: log_path.to_string_lossy().into_owned(),
            }
        }
    }
}

#[tauri::command]
fn show_hub(app: AppHandle) {
    show_hub_window(&app);
}

#[tauri::command]
fn hide_hub(app: AppHandle) {
    hide_hub_window(&app);
}

#[tauri::command]
fn show_pill(app: AppHandle) {
    show_pill_window(&app);
}

#[tauri::command]
fn hide_pill(app: AppHandle) {
    hide_pill_window(&app);
}

#[tauri::command]
fn get_pill_dock(state: State<'_, AppState>) -> String {
    state
        .pill_dock
        .lock()
        .map(|g| g.as_str().to_string())
        .unwrap_or_else(|_| PillDock::BottomRight.as_str().to_string())
}

#[tauri::command]
fn set_pill_dock(app: AppHandle, mode: String) -> String {
    let dock = PillDock::from_str_lossy(&mode);
    apply_pill_dock(&app, dock);
    dock.as_str().to_string()
}

#[tauri::command]
fn resize_pill(app: AppHandle, width: f64, height: f64) {
    if !width.is_finite() || !height.is_finite() {
        return;
    }
    let Some(pill) = app.get_webview_window(PILL_WINDOW_LABEL) else {
        return;
    };
    let dock = app
        .state::<AppState>()
        .pill_dock
        .lock()
        .map(|g| *g)
        .unwrap_or(PillDock::BottomRight);
    let clamped_w = width.clamp(120.0, 900.0);
    let clamped_h = height.clamp(36.0, 600.0);
    let scale = pill.scale_factor().unwrap_or(1.0);
    let new_phys_w = (clamped_w * scale).round() as u32;
    let new_phys_h = (clamped_h * scale).round() as u32;

    let anchor = match (pill.outer_position(), pill.outer_size()) {
        (Ok(pos), Ok(size)) => Some((pos.x, pos.x + size.width as i32, pos.y + size.height as i32)),
        _ => None,
    };

    let _ = pill.set_size(Size::Physical(PhysicalSize::new(new_phys_w, new_phys_h)));

    if let Some((left, right, bottom)) = anchor {
        let mut x = if dock == PillDock::TaskbarLeft {
            left
        } else {
            right - new_phys_w as i32
        };
        let mut y = bottom - new_phys_h as i32;
        if dock == PillDock::BottomRight {
            if let Ok(Some(monitor)) = pill.current_monitor().or_else(|_| app.primary_monitor()) {
                let work = monitor.work_area();
                let min_x = work.position.x;
                let min_y = work.position.y;
                let max_x = work.position.x + work.size.width as i32 - new_phys_w as i32;
                let max_y = work.position.y + work.size.height as i32 - new_phys_h as i32;
                if max_x >= min_x {
                    x = x.clamp(min_x, max_x);
                }
                if max_y >= min_y {
                    y = y.clamp(min_y, max_y);
                }
            }
        }
        let _ = pill.set_position(Position::Physical(PhysicalPosition::new(x, y)));
    }
    configure_pill_non_activating(&app);
}

#[tauri::command]
fn open_path(path: String) -> Result<(), String> {
    let trimmed = path.trim();
    if trimmed.is_empty() || trimmed.contains('\0') {
        return Err("Đường dẫn không hợp lệ.".to_string());
    }
    let lowered = trimmed.to_ascii_lowercase();
    if lowered.contains("://") || trimmed.starts_with(r"\\") {
        return Err("Chỉ cho phép mở đường dẫn cục bộ trên máy.".to_string());
    }

    let raw = PathBuf::from(trimmed);
    if !raw.exists() {
        return Err(format!("Đường dẫn không tồn tại: {trimmed}"));
    }

    let canonical = std::fs::canonicalize(&raw)
        .map_err(|e| format!("Không thể chuẩn hóa đường dẫn: {e}"))?;
    if !is_drive_local_path(&canonical) {
        return Err("Chỉ cho phép mở đường dẫn trên ổ đĩa cục bộ.".to_string());
    }

    let clean = strip_windows_verbatim_prefix(&canonical);
    let (data_dir, _) = resolve_log_paths();
    let in_data_dir = std::fs::canonicalize(&data_dir)
        .map(|d| canonical.starts_with(&d))
        .unwrap_or(false);

    if clean.is_dir() {
        #[cfg(windows)]
        {
            Command::new("explorer.exe")
                .arg(&clean)
                .spawn()
                .map_err(|e| format!("Không thể mở Explorer: {e}"))?;
            return Ok(());
        }
        #[cfg(not(windows))]
        {
            return Err("Chỉ hỗ trợ mở thư mục trên Windows.".to_string());
        }
    }

    if !in_data_dir && is_dangerous_extension(&clean) {
        return Err("Từ chối mở tệp thực thi.".to_string());
    }

    #[cfg(windows)]
    {
        if in_data_dir && !is_dangerous_extension(&clean) {
            win32::shell_open_path(&clean)
        } else {
            // Reveal non-app-data files safely in Explorer instead of executing them.
            let mut cmd = Command::new("explorer.exe");
            cmd.arg("/select,").arg(&clean);
            cmd.spawn()
                .map_err(|e| format!("Không thể mở Explorer: {e}"))?;
            Ok(())
        }
    }
    #[cfg(not(windows))]
    {
        Err("Chỉ hỗ trợ mở tệp trên Windows.".to_string())
    }
}

#[tauri::command]
fn quit_app(app: AppHandle, state: State<'_, AppState>) {
    state.quitting.store(true, Ordering::SeqCst);
    shutdown_service(&state.service);
    app.exit(0);
}

pub fn run() {
    #[cfg(windows)]
    let _instance_guard = match win32::acquire_single_instance(
        r"Local\PocketHID.Desktop.v3.SingleInstance",
        MAIN_WINDOW_TITLE,
    ) {
        Some(g) => g,
        None => return,
    };

    let (log_dir, log_path) = resolve_log_paths();
    let (token, init_error) = match generate_hex_token_256() {
        Ok(tok) => (tok, None),
        Err(err) => (String::new(), Some(format!("Không thể sinh token bảo mật: {err}"))),
    };

    let service_state = Arc::new(Mutex::new(ServiceState {
        port: None,
        token,
        version: env!("CARGO_PKG_VERSION").to_string(),
        error: init_error,
        log_dir: log_dir.to_string_lossy().into_owned(),
        log_path: log_path.to_string_lossy().into_owned(),
        child: None,
    }));

    let initial_dock = load_pill_dock();
    let app_state = AppState {
        service: Arc::clone(&service_state),
        pill_dock: Mutex::new(initial_dock),
        tray_dock_item: Mutex::new(None),
        quitting: AtomicBool::new(false),
    };

    let service_for_setup = Arc::clone(&service_state);
    let service_for_exit = Arc::clone(&service_state);

    let app = tauri::Builder::default()
        .manage(app_state)
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                let state = window.app_handle().state::<AppState>();
                if !state.quitting.load(Ordering::SeqCst)
                    && matches!(window.label(), MAIN_WINDOW_LABEL | PILL_WINDOW_LABEL)
                {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .setup(move |app| {
            let handle = app.handle().clone();
            position_pill(&handle, initial_dock);
            configure_pill_non_activating(&handle);
            start_pill_taskbar_watchdog(handle.clone());
            if let Err(err) = setup_tray(&handle) {
                if let Ok(guard) = service_for_setup.lock() {
                    append_log_line(Path::new(&guard.log_path), &format!("Tray init failed: {err}"));
                }
            }
            spawn_service(&handle, &service_for_setup);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            get_service_info,
            show_hub,
            hide_hub,
            show_pill,
            hide_pill,
            get_pill_dock,
            set_pill_dock,
            resize_pill,
            open_path,
            quit_app,
        ])
        .build(tauri::generate_context!())
        .expect("error while building PocketHID Desktop shell");

    app.run(move |_app_handle, event| {
        if let RunEvent::Exit = event {
            shutdown_service(&service_for_exit);
        }
    });
}
