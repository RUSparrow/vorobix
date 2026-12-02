//! Минимальная обвязка libVLC 3: libvlc.dll грузится во время работы (libloading),
//! поэтому для сборки не нужны ни заголовки, ни .lib — только сама VLC рядом.

use std::ffi::{c_char, c_int, c_uint, c_void, CString};
use std::path::{Path, PathBuf};

type Inst = *mut c_void;
type Mp = *mut c_void;
type Media = *mut c_void;

#[allow(non_snake_case)]
struct Api {
    _lib: libloading::Library,
    new: unsafe extern "C" fn(c_int, *const *const c_char) -> Inst,
    release: unsafe extern "C" fn(Inst),
    mp_new: unsafe extern "C" fn(Inst) -> Mp,
    mp_release: unsafe extern "C" fn(Mp),
    media_new_path: unsafe extern "C" fn(Inst, *const c_char) -> Media,
    media_release: unsafe extern "C" fn(Media),
    set_media: unsafe extern "C" fn(Mp, Media),
    set_hwnd: unsafe extern "C" fn(Mp, *mut c_void),
    play: unsafe extern "C" fn(Mp) -> c_int,
    set_pause: unsafe extern "C" fn(Mp, c_int),
    is_playing: unsafe extern "C" fn(Mp) -> c_int,
    get_time: unsafe extern "C" fn(Mp) -> i64,
    set_time: unsafe extern "C" fn(Mp, i64),
    get_length: unsafe extern "C" fn(Mp) -> i64,
    get_position: unsafe extern "C" fn(Mp) -> f32,
    set_position: unsafe extern "C" fn(Mp, f32),
    audio_set_volume: unsafe extern "C" fn(Mp, c_int) -> c_int,
    video_get_size: unsafe extern "C" fn(Mp, c_uint, *mut c_uint, *mut c_uint) -> c_int,
    video_set_mouse_input: unsafe extern "C" fn(Mp, c_uint),
    video_set_key_input: unsafe extern "C" fn(Mp, c_uint),
    get_state: unsafe extern "C" fn(Mp) -> c_int,
}

pub struct Player {
    api: Api,
    inst: Inst,
    mp: Mp,
    pub dir: PathBuf,
}

/// Где искать VLC: папка `vlc` рядом с программой, затем установленный VLC Modern, затем обычный VLC.
fn find_vlc() -> Option<PathBuf> {
    let mut c = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        if let Some(d) = exe.parent() {
            c.push(d.join("vlc"));
        }
    }
    if let Ok(la) = std::env::var("LOCALAPPDATA") {
        c.push(Path::new(&la).join("Programs").join("VLC Modern").join("vlc"));
    }
    c.push(PathBuf::from(r"C:\Program Files\VideoLAN\VLC"));
    c.into_iter().find(|d| d.join("libvlc.dll").exists())
}

fn wide(s: &Path) -> Vec<u16> {
    use std::os::windows::ffi::OsStrExt;
    s.as_os_str().encode_wide().chain(Some(0)).collect()
}

impl Player {
    pub fn new() -> Result<Player, String> {
        let dir = find_vlc().ok_or("Не найден VLC (libvlc.dll)")?;
        unsafe {
            // libvlc.dll тянет libvlccore.dll из той же папки
            windows_sys::Win32::System::LibraryLoader::SetDllDirectoryW(wide(&dir).as_ptr());
            std::env::set_var("VLC_PLUGIN_PATH", dir.join("plugins"));
            let lib = libloading::Library::new(dir.join("libvlc.dll")).map_err(|e| e.to_string())?;
            macro_rules! f {
                ($n:literal) => {
                    *lib.get(concat!($n, "\0").as_bytes()).map_err(|e| format!("{}: {}", $n, e))?
                };
            }
            let api = Api {
                new: f!("libvlc_new"),
                release: f!("libvlc_release"),
                mp_new: f!("libvlc_media_player_new"),
                mp_release: f!("libvlc_media_player_release"),
                media_new_path: f!("libvlc_media_new_path"),
                media_release: f!("libvlc_media_release"),
                set_media: f!("libvlc_media_player_set_media"),
                set_hwnd: f!("libvlc_media_player_set_hwnd"),
                play: f!("libvlc_media_player_play"),
                set_pause: f!("libvlc_media_player_set_pause"),
                is_playing: f!("libvlc_media_player_is_playing"),
                get_time: f!("libvlc_media_player_get_time"),
                set_time: f!("libvlc_media_player_set_time"),
                get_length: f!("libvlc_media_player_get_length"),
                get_position: f!("libvlc_media_player_get_position"),
                set_position: f!("libvlc_media_player_set_position"),
                audio_set_volume: f!("libvlc_audio_set_volume"),
                video_get_size: f!("libvlc_video_get_size"),
                video_set_mouse_input: f!("libvlc_video_set_mouse_input"),
                video_set_key_input: f!("libvlc_video_set_key_input"),
                get_state: f!("libvlc_media_player_get_state"),
                _lib: lib,
            };
            let args: Vec<CString> = ["--no-video-title-show", "--quiet", "--no-osd", "--avcodec-hw=any"]
                .iter()
                .map(|s| CString::new(*s).unwrap())
                .collect();
            let argv: Vec<*const c_char> = args.iter().map(|s| s.as_ptr()).collect();
            let inst = (api.new)(argv.len() as c_int, argv.as_ptr());
            if inst.is_null() {
                return Err("libvlc_new не удалось".into());
            }
            let mp = (api.mp_new)(inst);
            (api.video_set_mouse_input)(mp, 0);
            (api.video_set_key_input)(mp, 0);
            Ok(Player { api, inst, mp, dir })
        }
    }

    pub fn set_hwnd(&self, hwnd: *mut c_void) {
        unsafe { (self.api.set_hwnd)(self.mp, hwnd) }
    }

    pub fn open(&self, path: &Path) {
        let c = CString::new(path.to_string_lossy().as_bytes()).unwrap();
        unsafe {
            let m = (self.api.media_new_path)(self.inst, c.as_ptr());
            (self.api.set_media)(self.mp, m);
            (self.api.media_release)(m);
            (self.api.play)(self.mp);
        }
    }

    pub fn toggle(&self) {
        unsafe {
            if (self.api.is_playing)(self.mp) != 0 {
                (self.api.set_pause)(self.mp, 1)
            } else {
                (self.api.play)(self.mp);
            }
        }
    }
    pub fn playing(&self) -> bool { unsafe { (self.api.is_playing)(self.mp) != 0 } }
    pub fn time(&self) -> i64 { unsafe { (self.api.get_time)(self.mp) } }
    pub fn length(&self) -> i64 { unsafe { (self.api.get_length)(self.mp) } }
    pub fn position(&self) -> f32 { unsafe { (self.api.get_position)(self.mp) } }
    pub fn set_position(&self, p: f32) { unsafe { (self.api.set_position)(self.mp, p.clamp(0.0, 1.0)) } }
    /// libvlc_state_t: 3 = Playing, 4 = Paused
    pub fn state(&self) -> i32 { unsafe { (self.api.get_state)(self.mp) } }
    pub fn skip(&self, ms: i64) {
        let len = self.length();
        let mut t = self.time() + ms;
        if len > 0 {
            t = t.min(len - 500);
        }
        unsafe { (self.api.set_time)(self.mp, t.max(0)) }
    }
    pub fn set_volume(&self, v: f32) {
        unsafe { (self.api.audio_set_volume)(self.mp, (v.clamp(0.0, 1.0) * 100.0) as c_int); }
    }
    pub fn video_size(&self) -> Option<(u32, u32)> {
        let (mut w, mut h) = (0u32, 0u32);
        let r = unsafe { (self.api.video_get_size)(self.mp, 0, &mut w, &mut h) };
        (r == 0 && w > 0 && h > 0).then_some((w, h))
    }
}

impl Drop for Player {
    fn drop(&mut self) {
        unsafe {
            (self.api.mp_release)(self.mp);
            (self.api.release)(self.inst);
        }
    }
}
