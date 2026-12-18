//! "Importar do FortiClient instalado" (Windows): le as conexoes SSL-VPN
//! direto do registro, sem backup e sem senha.
//!
//! O FortiClient guarda cada conexao em
//! `HKLM\SOFTWARE\Fortinet\FortiClient\Sslvpn\Tunnels\<nome>`, com o
//! endereco no valor `Server` (`host:porta`, varios separados por `;`).
//! A leitura nao precisa de administrador. Olha a visao de 64 e a de 32
//! bits (FortiClient antigo grava em `WOW6432Node`).

/// Pares (nome, servidor) das conexoes do FortiClient deste computador.
#[cfg(windows)]
pub fn installed_tunnels() -> Result<Vec<(String, String)>, String> {
    use std::ptr::{null, null_mut};

    use windows_sys::Win32::Foundation::{ERROR_NO_MORE_ITEMS, ERROR_SUCCESS};
    use windows_sys::Win32::System::Registry::{
        RegCloseKey, RegEnumKeyExW, RegGetValueW, RegOpenKeyExW, HKEY, HKEY_LOCAL_MACHINE,
        KEY_READ, KEY_WOW64_32KEY, KEY_WOW64_64KEY, RRF_RT_REG_SZ,
    };

    const TUNNELS: &str = r"SOFTWARE\Fortinet\FortiClient\Sslvpn\Tunnels";

    fn wide(s: &str) -> Vec<u16> {
        s.encode_utf16().chain(std::iter::once(0)).collect()
    }

    let path = wide(TUNNELS);
    let server = wide("Server");
    let mut out: Vec<(String, String)> = Vec::new();
    let mut found_key = false;
    for view in [KEY_WOW64_64KEY, KEY_WOW64_32KEY] {
        let mut key: HKEY = null_mut();
        // SAFETY: ponteiros validos durante as chamadas; a chave e' fechada
        unsafe {
            if RegOpenKeyExW(
                HKEY_LOCAL_MACHINE,
                path.as_ptr(),
                0,
                KEY_READ | view,
                &mut key,
            ) != ERROR_SUCCESS
            {
                continue;
            }
            found_key = true;
            let mut i = 0u32;
            loop {
                let mut name = [0u16; 256];
                let mut len = name.len() as u32;
                let r = RegEnumKeyExW(
                    key,
                    i,
                    name.as_mut_ptr(),
                    &mut len,
                    null(),
                    null_mut(),
                    null_mut(),
                    null_mut(),
                );
                if r == ERROR_NO_MORE_ITEMS {
                    break;
                }
                i += 1;
                if r != ERROR_SUCCESS {
                    continue;
                }
                let mut sub = name[..len as usize].to_vec();
                sub.push(0);
                let mut buf = [0u16; 1024];
                let mut bytes = (buf.len() * 2) as u32;
                let r = RegGetValueW(
                    key,
                    sub.as_ptr(),
                    server.as_ptr(),
                    RRF_RT_REG_SZ,
                    null_mut(),
                    buf.as_mut_ptr().cast(),
                    &mut bytes,
                );
                if r != ERROR_SUCCESS {
                    continue;
                }
                let n = (bytes as usize / 2).min(buf.len());
                let value = String::from_utf16_lossy(&buf[..n])
                    .trim_end_matches('\0')
                    .to_string();
                let nome = String::from_utf16_lossy(&name[..len as usize]);
                if !out.iter().any(|(n, _)| *n == nome) {
                    out.push((nome, value));
                }
            }
            RegCloseKey(key);
        }
    }
    if !found_key {
        return Err("O FortiClient não está instalado neste computador \
                    (ou não tem conexões SSL-VPN)."
            .into());
    }
    Ok(out)
}

/// Padrao "verificar atualizacoes" marcado no instalador
/// (`HKLM\SOFTWARE\VerkomVPN\CheckUpdates`, DWORD; Python
/// `machine_check_updates`). `None` = o instalador nao gravou.
#[cfg(windows)]
pub fn machine_check_updates() -> Option<bool> {
    use windows_sys::Win32::Foundation::ERROR_SUCCESS;
    use windows_sys::Win32::System::Registry::{
        RegGetValueW, HKEY_LOCAL_MACHINE, RRF_RT_REG_DWORD, RRF_SUBKEY_WOW6464KEY,
    };
    let key: Vec<u16> = r"SOFTWARE\VerkomVPN"
        .encode_utf16()
        .chain(std::iter::once(0))
        .collect();
    let name: Vec<u16> = "CheckUpdates"
        .encode_utf16()
        .chain(std::iter::once(0))
        .collect();
    let mut v: u32 = 0;
    let mut size = std::mem::size_of::<u32>() as u32;
    // SAFETY: ponteiros validos durante a chamada; o valor e' um u32
    let r = unsafe {
        RegGetValueW(
            HKEY_LOCAL_MACHINE,
            key.as_ptr(),
            name.as_ptr(),
            RRF_RT_REG_DWORD | RRF_SUBKEY_WOW6464KEY,
            std::ptr::null_mut(),
            (&mut v as *mut u32).cast(),
            &mut size,
        )
    };
    (r == ERROR_SUCCESS).then_some(v != 0)
}

/// Fora do Windows nao ha registro (o item do menu nem aparece).
#[cfg(not(windows))]
pub fn installed_tunnels() -> Result<Vec<(String, String)>, String> {
    Err("Disponível só no Windows. Aqui, importe o backup ou o .reg do FortiClient.".into())
}
