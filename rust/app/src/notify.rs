//! Notificacoes do sistema ("VPN conectada", "VPN caiu", "insira o
//! token", "Nova versão…") — Python: `Gio.Notification` no Linux e
//! `QSystemTrayIcon.showMessage` no Windows.
//!
//! - Linux: `org.freedesktop.Notifications` pelo D-Bus (o mesmo `zbus` da
//!   bandeja).
//! - Windows: notificacao nativa (toast). O Windows so' mostra a de um app
//!   cujo atalho no menu Iniciar tem o mesmo AppUserModelID: o instalador
//!   grava o ID no atalho e o app declara o seu ao iniciar (`set_app_id`).
//!
//! Falhar nunca atrapalha o app: a entrega roda numa thread propria e o
//! erro so' vai para o stderr. O texto nunca leva IP nem senha (regra 8):
//! quem monta e' a sessao, com o nome da conexao.

/// Mostra a notificacao sem travar a interface.
pub fn show(title: &str, body: &str) {
    let (title, body) = (title.to_string(), body.to_string());
    let _ = std::thread::Builder::new()
        .name("notificacao".into())
        .spawn(move || {
            if let Err(e) = deliver(&title, &body) {
                eprintln!("notificacao nao entregue: {e}");
            }
        });
}

#[cfg(not(windows))]
fn deliver(title: &str, body: &str) -> Result<(), String> {
    use std::collections::HashMap;
    use zbus::zvariant::Value;

    let conn = zbus::blocking::Connection::session().map_err(|e| e.to_string())?;
    // `desktop-entry`: o GNOME agrupa pelo .desktop do app
    let hints: HashMap<&str, Value> =
        HashMap::from([("desktop-entry", Value::from(crate::autostart::APP_ID))]);
    conn.call_method(
        Some("org.freedesktop.Notifications"),
        "/org/freedesktop/Notifications",
        Some("org.freedesktop.Notifications"),
        "Notify",
        &(
            crate::autostart::APP_NAME,
            0u32,
            crate::autostart::ICON,
            title,
            body,
            Vec::<&str>::new(),
            hints,
            5000i32,
        ),
    )
    .map_err(|e| e.to_string())?;
    Ok(())
}

/// AppUserModelID do app no Windows (o atalho do instalador usa o mesmo).
#[cfg(windows)]
pub const APP_USER_MODEL_ID: &str = crate::autostart::APP_ID;

/// Declara o AppUserModelID do processo (chamar no inicio do `main`): as
/// notificacoes e a barra de tarefas ficam ligadas ao atalho do app.
#[cfg(windows)]
pub fn set_app_id() {
    use windows_sys::Win32::UI::Shell::SetCurrentProcessExplicitAppUserModelID;
    let id: Vec<u16> = APP_USER_MODEL_ID
        .encode_utf16()
        .chain(std::iter::once(0))
        .collect();
    // SAFETY: string terminada em zero, valida durante a chamada
    unsafe {
        SetCurrentProcessExplicitAppUserModelID(id.as_ptr());
    }
}

#[cfg(windows)]
fn deliver(title: &str, body: &str) -> Result<(), String> {
    use windows::core::HSTRING;
    use windows::Data::Xml::Dom::XmlDocument;
    use windows::UI::Notifications::{ToastNotification, ToastNotificationManager};

    let xml = toast_xml(title, body);
    let doc = XmlDocument::new().map_err(|e| e.to_string())?;
    doc.LoadXml(&HSTRING::from(xml))
        .map_err(|e| e.to_string())?;
    let toast = ToastNotification::CreateToastNotification(&doc).map_err(|e| e.to_string())?;
    ToastNotificationManager::CreateToastNotifierWithId(&HSTRING::from(APP_USER_MODEL_ID))
        .and_then(|n| n.Show(&toast))
        .map_err(|e| e.to_string())
}

/// XML do toast (modelo generico: titulo + texto).
#[cfg_attr(not(windows), allow(dead_code))]
fn toast_xml(title: &str, body: &str) -> String {
    format!(
        "<toast><visual><binding template=\"ToastGeneric\">\
         <text>{}</text><text>{}</text></binding></visual></toast>",
        escape(title),
        escape(body)
    )
}

/// Escapa o texto para dentro do XML do toast.
#[cfg_attr(not(windows), allow(dead_code))]
fn escape(s: &str) -> String {
    s.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
        .replace('\'', "&apos;")
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Manual: com um D-Bus de sessao (DBUS_SESSION_BUS_ADDRESS), faz a
    /// chamada `Notify` de verdade (`cargo test -- --ignored notify_dbus`).
    #[cfg(not(windows))]
    #[test]
    #[ignore]
    fn notify_dbus_call() {
        let r = deliver("VPN conectada", "Prefeitura Exemplo pelo endereço 1");
        eprintln!("resultado: {r:?}");
    }

    #[test]
    fn toast_xml_escapes_the_text() {
        let x = toast_xml("VPN conectada", "A&B <Matriz> \"1\"");
        assert!(x.contains("<text>VPN conectada</text>"));
        assert!(x.contains("<text>A&amp;B &lt;Matriz&gt; &quot;1&quot;</text>"));
        assert!(x.starts_with("<toast>") && x.ends_with("</toast>"));
    }
}
