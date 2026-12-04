// Single live entry. Readers validate the generation under the same lock as release.
use std::sync::Mutex;

static TABLE: Mutex<(i64, Option<i32>)> = Mutex::new((0, None));

#[no_mangle]
pub unsafe extern "C" fn rust_create(initial: i32, output: *mut i64) -> i32 {
    let Ok(mut entry) = TABLE.lock() else { return 1 };
    let Some(next) = entry.0.checked_add(1) else { return 2 };
    if entry.1.is_some() || output.is_null() { return 3; }
    *entry = (next, Some(initial));
    *output = next;
    0
}

#[no_mangle]
pub unsafe extern "C" fn rust_read(token: i64, output: *mut i32) -> i32 {
    let Ok(entry) = TABLE.lock() else { return 1 };
    let Some(value) = entry.1 else { return 2 };
    if token != entry.0 || output.is_null() { return 3; }
    *output = value;
    0
}

#[no_mangle]
pub extern "C" fn rust_release(token: i64) {
    if let Ok(mut entry) = TABLE.lock() {
        if entry.0 == token { entry.1 = None; }
    }
}
