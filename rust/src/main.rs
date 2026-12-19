//! Vorobix: Rust prototype of the player shell (Windows).
//!
//! UI: Slint. Video: the same libVLC as the main Python version.
//! libVLC draws into a Win32 child window that covers the upper part of the window above the buttons.

#![windows_subsystem = "windows"]

mod vlc;

use std::cell::Cell;
use std::ffi::c_void;
use std::path::PathBuf;
use std::rc::Rc;
use std::time::{Duration, Instant};

use raw_window_handle::{HasWindowHandle, RawWindowHandle};
use slint::ComponentHandle;
use windows_sys::Win32::Foundation::HWND;
use windows_sys::Win32::Graphics::Dwm::DwmSetWindowAttribute;
use windows_sys::Win32::Graphics::Gdi::{GetStockObject, BLACK_BRUSH, HBRUSH};
use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
use windows_sys::Win32::UI::WindowsAndMessaging::*;

slint::include_modules!();

const MEDIA_EXT: &[&str] = &["mp4", "mkv", "avi", "mov", "webm", "wmv", "flv", "m4v", "ts", "mpg", "mpeg", "mp3", "flac", "wav", "m4a", "ogg", "opus"];

fn fmt(ms: i64) -> String {
    let s = ms.max(0) / 1000;
    format!("{:02}:{:02}:{:02}", s / 3600, s % 3600 / 60, s % 60)
}

fn wstr(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(Some(0)).collect()
}

fn main_hwnd(app: &AppWindow) -> Option<HWND> {
    let wh = app.window().window_handle();
    let h = wh.window_handle().ok()?;
    match h.as_raw() {
        RawWindowHandle::Win32(w) => Some(w.hwnd.get() as HWND),
        _ => None,
    }
}

/// Black child window for the video. libVLC creates its own window inside it and draws there.
unsafe fn create_video_child(parent: HWND) -> HWND {
    let class = wstr("VorobixVideo");
    let hinst = GetModuleHandleW(std::ptr::null());
    let wc = WNDCLASSW {
        style: 0,
        lpfnWndProc: Some(DefWindowProcW),
        cbClsExtra: 0,
        cbWndExtra: 0,
        hInstance: hinst,
        hIcon: std::ptr::null_mut(),
        hCursor: LoadCursorW(std::ptr::null_mut(), IDC_ARROW),
        hbrBackground: GetStockObject(BLACK_BRUSH) as HBRUSH,
        lpszMenuName: std::ptr::null(),
        lpszClassName: class.as_ptr(),
    };
    RegisterClassW(&wc);
    // the Slint window must not draw over the child window
    let style = GetWindowLongW(parent, GWL_STYLE);
    SetWindowLongW(parent, GWL_STYLE, style | WS_CLIPCHILDREN as i32);
    // dark Windows 11 title bar
    let dark: i32 = 1;
    DwmSetWindowAttribute(parent, 20, &dark as *const i32 as *const c_void, 4);
    CreateWindowExW(0, class.as_ptr(), std::ptr::null(), WS_CHILD | WS_CLIPSIBLINGS,
        0, 0, 10, 10, parent, std::ptr::null_mut(), hinst, std::ptr::null())
}

fn main() {
    let t0 = Instant::now();
    let app = AppWindow::new().expect("window");
    let player = match vlc::Player::new() {
        Ok(p) => Rc::new(p),
        Err(e) => {
            rfd::MessageDialog::new().set_title("Vorobix").set_description(&e).show();
            return;
        }
    };
    player.set_volume(0.8);

    let child: Rc<Cell<HWND>> = Rc::new(Cell::new(std::ptr::null_mut()));
    let fitted = Rc::new(Cell::new(false));
    let last_geo = Rc::new(Cell::new((0i32, 0i32, 0i32, 0i32)));

    // ── actions ──────────────────────────────────────────────────────────
    let open_path = {
        let (player, app_w, child, fitted) = (player.clone(), app.as_weak(), child.clone(), fitted.clone());
        move |p: PathBuf| {
            let app = app_w.unwrap();
            fitted.set(false);
            app.set_has_media(true);
            unsafe { ShowWindow(child.get(), SW_SHOW) };
            player.open(&p);
            if let Some(name) = p.file_name() {
                app.set_window_title(format!("{} — Vorobix (Rust)", name.to_string_lossy()).into());
            }
        }
    };
    let open_path = Rc::new(open_path);
    {
        let open_path = open_path.clone();
        app.on_open_file(move || {
            let exts: Vec<&str> = MEDIA_EXT.to_vec();
            if let Some(p) = rfd::FileDialog::new().add_filter("Media files", &exts).pick_file() {
                open_path(p);
            }
        });
    }
    {
        let player = player.clone();
        app.on_toggle_play(move || player.toggle());
    }
    {
        let player = player.clone();
        app.on_skip(move |s| player.skip(s as i64 * 1000));
    }
    {
        let player = player.clone();
        app.on_seek(move |v| player.set_position(v));
    }
    {
        let player = player.clone();
        app.on_set_volume(move |v| player.set_volume(v));
    }

    // ── once the window has an HWND: the video child window, then the file from the command line.
    // The file cannot be opened earlier: without a window libVLC makes its own "VLC (Direct3D11 output)".
    let setup = slint::Timer::default();
    {
        let (app_w, player, child, open_path) = (app.as_weak(), player.clone(), child.clone(), open_path.clone());
        setup.start(slint::TimerMode::Repeated, Duration::from_millis(20), move || {
            if !child.get().is_null() {
                return;
            }
            let app = app_w.unwrap();
            let Some(hwnd) = main_hwnd(&app) else { return };
            let c = unsafe { create_video_child(hwnd) };
            child.set(c);
            player.set_hwnd(c);
            if let Some(arg) = std::env::args().nth(1) {
                open_path(PathBuf::from(arg));
            }
            if std::env::var("VLCMODERN_RS_TIMING").is_ok() {
                eprintln!("window ready in {} ms", t0.elapsed().as_millis());
            }
        });
    }

    // ── 5 times a second: time, child window position, fitting to the video ──
    let timer = slint::Timer::default();
    {
        let (app_w, player, child, fitted, last_geo) = (app.as_weak(), player.clone(), child.clone(), fitted.clone(), last_geo.clone());
        timer.start(slint::TimerMode::Repeated, Duration::from_millis(200), move || {
            let app = app_w.unwrap();
            let c = child.get();
            if c.is_null() {
                return;
            }
            let win = app.window();
            let sf = win.scale_factor();
            let size = win.size(); // physical pixels
            let ctrl = (app.get_controls_height() * sf).round() as i32;
            let geo = (0, 0, size.width as i32, (size.height as i32 - ctrl).max(1));
            if geo != last_geo.get() {
                last_geo.set(geo);
                unsafe { SetWindowPos(c, std::ptr::null_mut(), geo.0, geo.1, geo.2, geo.3, SWP_NOZORDER | SWP_NOACTIVATE) };
            }
            if !app.get_has_media() {
                return;
            }
            let len = player.length();
            app.set_playing(player.playing());
            app.set_cur_time(fmt(player.time()).into());
            app.set_total_time(if len > 0 { fmt(len) } else { "--:--:--".into() }.into());
            app.set_position(player.position());
            // window shaped like the video: same video height, width from the aspect ratio
            if !fitted.get() {
                if let Some((vw, vh)) = player.video_size() {
                    fitted.set(true);
                    if !win.is_maximized() && !win.is_fullscreen() {
                        let video_h = (geo.3 as f32).max(360.0 * sf);
                        let mut w = video_h * vw as f32 / vh as f32;
                        let min_w = 480.0 * sf;
                        let mut h = video_h;
                        if w < min_w {
                            w = min_w;
                            h = w * vh as f32 / vw as f32;
                        }
                        let max_w = 1800.0 * sf;
                        if w > max_w {
                            w = max_w;
                            h = w * vh as f32 / vw as f32;
                        }
                        win.set_size(slint::PhysicalSize::new(w.round() as u32, (h.round() as i32 + ctrl) as u32));
                    }
                }
            }
        });
    }

    app.run().expect("event loop");
    // As in the Python version: exit at once without waiting for libVLC to stop its threads.
    unsafe {
        windows_sys::Win32::System::Threading::TerminateProcess(
            windows_sys::Win32::System::Threading::GetCurrentProcess(), 0);
    }
}
