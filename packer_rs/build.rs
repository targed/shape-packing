fn main() {
    let target_os = std::env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
    let has_python = std::env::var_os("CARGO_FEATURE_PYTHON").is_some();
    if target_os == "macos" && has_python {
        // Scope dynamic_lookup strictly to the PyO3 extension cdylib on macOS.
        println!("cargo:rustc-cdylib-link-arg=-undefined");
        println!("cargo:rustc-cdylib-link-arg=dynamic_lookup");
    }
}
