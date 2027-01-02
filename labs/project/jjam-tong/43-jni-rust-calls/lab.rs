//! Java가 부르는 Rust 함수. 기록을 남기는 함수와 남기지 않는 함수를 일부러 섞었다.
use std::cell::RefCell;
use std::ffi::c_void;

thread_local! { static RECORD: RefCell<(usize, Vec<String>)> = const { RefCell::new((0, Vec::new())) }; }

/// 함수가 끝날 때까지 들고 있으면 호출 깊이가 맞는다.
struct Entered;
impl Drop for Entered {
    fn drop(&mut self) { RECORD.with(|r| r.borrow_mut().0 -= 1); }
}
fn enter(name: &str) -> Option<Entered> {
    std::env::var_os("LAB_RECORD")?;
    RECORD.with(|r| { let mut r = r.borrow_mut(); let depth = r.0; r.1.push(format!("{}{name}", "  ".repeat(depth))); r.0 += 1; });
    Some(Entered)
}

fn clamp(value: i32) -> i32 { if value > 100 { 100 } else { value } }     // 기록을 넣지 않은 함수
fn adjust(value: i32) -> i32 { let _call = enter("adjust"); clamp(value + 1) }
fn fallback(value: i32) -> i32 { let _call = enter("fallback"); value.saturating_abs() }
fn bonus(value: i32) -> i32 { let _call = enter("bonus"); value + 50 }

static HOOKS: [fn(i32) -> i32; 1] = [bonus];                                // 이름이 아니라 함수 포인터로 부른다

fn score(value: i32) -> i32 {
    let _call = enter("score");
    if value < 0 { return fallback(value); }
    if value == 0 { return HOOKS[value as usize](value); }
    adjust(adjust(value * 2))
}

#[no_mangle]
pub extern "system" fn Java_Lab_score(_env: *mut c_void, _class: *mut c_void, value: i32) -> i32 {
    let result = score(value);
    RECORD.with(|r| for call in r.borrow_mut().1.drain(..) { eprintln!("{call}"); });
    result
}
