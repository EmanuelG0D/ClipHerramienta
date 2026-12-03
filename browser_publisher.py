import os
import re
import sys
import time
from typing import Callable, Dict, Any, List, Optional
from datetime import datetime
from pathlib import Path

FB_PROFILE_PREFERRED = r"c:\Users\ehhig\Desktop\tv o algo asi\facebook_bot\fb_profile"
DEFAULT_PROFILE = os.path.join(os.environ.get("USERPROFILE", "C:\\"), ".openshorts_chrome_profile")
REELS_COMPOSER_URL = "https://business.facebook.com/latest/reels_composer"


def get_profile_dir() -> str:
    env_dir = os.environ.get("FB_PROFILE_DIR", "").strip()
    if env_dir:
        os.makedirs(env_dir, exist_ok=True)
        return env_dir
    if os.path.exists(FB_PROFILE_PREFERRED):
        return FB_PROFILE_PREFERRED
    os.makedirs(DEFAULT_PROFILE, exist_ok=True)
    return DEFAULT_PROFILE


def build_caption(title: str = "", description: str = "", prefer_short_desc: bool = False) -> str:
    """Build clean caption text without placeholder titles or duplicated title/description."""
    cleaned_title = (title or "").strip()
    if cleaned_title.lower().startswith("clip #") or cleaned_title.lower().startswith("clip ") or cleaned_title.lower() == "viral short":
        cleaned_title = ""

    cleaned_desc = (description or "").strip()
    if prefer_short_desc and cleaned_desc:
        return cleaned_desc
    if cleaned_title and cleaned_desc:
        if cleaned_title in cleaned_desc:
            return cleaned_desc
        return f"{cleaned_title}\n\n{cleaned_desc}"
    return cleaned_title or cleaned_desc


def _install_upload_interceptor(target) -> None:
    target.add_init_script("""
        const origClick = HTMLInputElement.prototype.click;
        HTMLInputElement.prototype.click = function() {
            if (this.type === 'file') {
                this.id = 'openshorts_active_upload_input';
                this.style.display = 'block';
                this.style.opacity = '0';
                this.style.position = 'fixed';
                if (!this.parentElement) {
                    document.body.appendChild(this);
                }
            }
            return origClick.apply(this, arguments);
        };
    """)


def _publish_single_on_page(
    page,
    abs_video_path: str,
    caption: str,
    auto_click_publish: bool = True,
    schedule_datetime: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Run the Meta Business Suite Reels Composer flow on an already-open Playwright page."""
    print(f"[*] Navegando a Meta Reels Composer...", flush=True)
    page.goto(REELS_COMPOSER_URL, timeout=45000, wait_until="domcontentloaded")

    add_btn = page.locator('div[role="button"]:has-text("Agregar video")').first
    try:
        add_btn.wait_for(state="visible", timeout=15000)
    except Exception:
        pass

    if "login" in page.url or "checkpoint" in page.url:
        return {"success": False, "error": "La sesión de Facebook expiró o requiere inicio de sesión en fb_profile."}

    # 1. Clic en "Agregar video"
    print("[*] Localizando botón Agregar video...", flush=True)
    add_btn.click()

    file_input = page.locator('#openshorts_active_upload_input').first
    try:
        file_input.wait_for(state="attached", timeout=5000)
    except Exception:
        time.sleep(1)

    print(f"[*] Inyectando archivo de video ({file_input.count()} input encontrado)...", flush=True)
    file_input.set_input_files(abs_video_path)
    print("[+] Video asociado correctamente.", flush=True)

    # 2. Escribir descripción y hashtags
    print("[*] Escribiendo título, descripción y hashtags...", flush=True)
    textbox = page.locator('div[role="textbox"]').first
    if textbox.is_visible(timeout=8000):
        textbox.click()
        time.sleep(0.3)
        page.keyboard.insert_text(caption)
        time.sleep(0.5)
        page.keyboard.press("Escape")
        print("[+] Texto insertado con éxito y dropdown cerrado.", flush=True)
    else:
        page.keyboard.type(caption)
        page.keyboard.press("Escape")

    # 3. Esperar a que el botón Siguiente esté habilitado (Meta procesa el video)
    print("[*] Esperando que Meta procese el video y habilite el botón Siguiente...", flush=True)
    siguiente_btn = None
    for attempt in range(60):  # Hasta 120 segundos
        siguiente = page.locator('div[role="button"]:has-text("Siguiente"), button:has-text("Siguiente")').last
        if siguiente.is_visible():
            aria = siguiente.get_attribute("aria-disabled")
            dis = siguiente.get_attribute("disabled")
            if aria != "true" and dis is None:
                siguiente_btn = siguiente
                print(f"[+] ¡Botón Siguiente habilitado tras {attempt * 2} segundos!", flush=True)
                break
        time.sleep(2)

    if not siguiente_btn:
        os.makedirs("scratch", exist_ok=True)
        page.screenshot(path="scratch/meta_timeout_failure.png")
        return {"success": False, "error": "Meta tardó demasiado en procesar el video o el botón Siguiente no se activó."}

    # 4. Paso 1 -> Paso 2 (Editar)
    print("[*] Avanzando a Paso 2 (Editar)...", flush=True)
    siguiente_btn.click()
    time.sleep(2)

    # 5. Paso 2 -> Paso 3 (Compartir / Programar)
    print("[*] Avanzando a Paso 3...", flush=True)
    siguiente2 = page.locator('div[role="button"]:has-text("Siguiente"), button:has-text("Siguiente")').last
    if siguiente2.is_visible(timeout=10000):
        siguiente2.click()
        time.sleep(2)

    # 6. Si es modo PROGRAMACIÓN, seleccionar "Programar" y fijar fecha/hora
    is_scheduled = False
    if schedule_datetime:
        print(f"[*] Configurando programación para {schedule_datetime.strftime('%Y-%m-%d %H:%M')}...", flush=True)
        btns = page.locator('div[role="button"]:has-text("Programar")')
        for i in range(btns.count()):
            b = btns.nth(i)
            if b.inner_text().strip() == "Programar":
                b.click()
                time.sleep(1.5)
                break

        # Hora y minutos
        hour_str = f"{schedule_datetime.hour:02d}"
        min_str = f"{schedule_datetime.minute:02d}"
        h_input = page.locator('input[aria-label="horas"]')
        m_input = page.locator('input[aria-label="minutos"]')
        if h_input.count() > 0:
            h_input.click()
            page.keyboard.press("Control+A")
            page.keyboard.type(hour_str)
            time.sleep(0.2)
        if m_input.count() > 0:
            m_input.click()
            page.keyboard.press("Control+A")
            page.keyboard.type(min_str)
            time.sleep(0.2)

        # Fecha si es un día futuro
        today = datetime.now().date()
        if schedule_datetime.date() > today:
            print(f"[*] Fijando fecha futura ({schedule_datetime.day})...", flush=True)
            date_input = page.locator(
                'input[aria-label*="Fecha" i], input[aria-label*="Date" i], '
                'input[placeholder*="/"], input[value*="/"], input[value*="202"]'
            ).first
            if date_input.count() > 0:
                date_input.click()
                time.sleep(0.8)
                day_cell = page.locator('[role="gridcell"]').filter(
                    has_text=re.compile(rf"^\s*{schedule_datetime.day}\s*$")
                ).first
                if day_cell.is_visible(timeout=3000):
                    day_cell.click()
                    time.sleep(0.8)
                else:
                    page.keyboard.press("Escape")

        is_scheduled = True
        print("[+] Opciones de programación fijadas correctamente.", flush=True)
        time.sleep(1.5)

    # 7. Botón final: estricto "Programar" vs "Compartir"/"Publicar"
    action_btn_text = "Programar" if is_scheduled else "Compartir"
    btn_selector = (
        'div[role="button"]:has-text("Programar"), button:has-text("Programar")'
        if is_scheduled else
        'div[role="button"]:has-text("Compartir"), button:has-text("Compartir"), '
        'div[role="button"]:has-text("Publicar"), button:has-text("Publicar")'
    )
    submit_btn = None
    print(f"[*] Esperando botón final de {action_btn_text}...", flush=True)
    for attempt in range(20):  # Hasta 40 segundos
        candidate = page.locator(btn_selector).last
        if candidate.is_visible():
            aria = candidate.get_attribute("aria-disabled")
            dis = candidate.get_attribute("disabled")
            if aria != "true" and dis is None:
                submit_btn = candidate
                print(f"[+] Botón final {action_btn_text} habilitado tras {attempt * 2} segundos!", flush=True)
                break
        time.sleep(2)

    if not submit_btn:
        os.makedirs("scratch", exist_ok=True)
        page.screenshot(path="scratch/meta_final_button_failure.png")
        return {"success": False, "error": f"No se habilitó el botón final de {action_btn_text} en Meta."}

    if auto_click_publish:
        print(f"[*] ¡Haciendo clic en {action_btn_text}!", flush=True)
        submit_btn.click()
        print("[*] Esperando confirmación de Meta...", flush=True)

        for _ in range(20):  # Hasta 40 segundos
            time.sleep(2)
            listo_btn = page.locator('div[role="button"]:has-text("Listo"), button:has-text("Listo")').first
            if listo_btn.is_visible():
                listo_btn.click()
                time.sleep(1.5)
                break
            if "reels_composer" not in page.url:
                break
            if page.locator(btn_selector).count() == 0:
                break

        if is_scheduled:
            print(f"[+] ¡Reel programado exitosamente en Meta para {schedule_datetime.strftime('%Y-%m-%d %H:%M')}!", flush=True)
            return {
                "success": True,
                "published": False,
                "scheduled": True,
                "scheduled_time": schedule_datetime.isoformat(),
                "message": f"¡Reel programado con éxito en Meta para el {schedule_datetime.strftime('%d/%m a las %I:%M %p')}!"
            }
        print("[+] ¡Reel publicado exitosamente en Meta Business Suite!", flush=True)
        return {
            "success": True,
            "published": True,
            "scheduled": False,
            "message": "¡Reel publicado con éxito en tu página de Facebook!"
        }

    return {
        "success": True,
        "published": False,
        "scheduled": is_scheduled,
        "message": "Video preparado en Meta Reels Composer."
    }


def publish_to_facebook(
    video_path: str,
    caption: str,
    auto_click_publish: bool = True,
    schedule_datetime: Optional[datetime] = None
) -> Dict[str, Any]:
    """
    Subida y publicación o programación 100% automática en Meta Business Suite Reels Composer
    usando la sesión autenticada de fb_profile.
    """
    profile_dir = get_profile_dir()
    abs_video_path = str(Path(video_path).resolve())

    if not os.path.exists(abs_video_path):
        return {"success": False, "error": f"Archivo de video no encontrado: {abs_video_path}"}

    from playwright.sync_api import sync_playwright

    print(f"\n==================================================")
    action_name = "Programador" if schedule_datetime else "Auto-publicador"
    print(f"[*] Iniciando {action_name} de Reels en Facebook...")
    print(f"[*] Video: {abs_video_path}")
    print(f"[*] Perfil: {profile_dir}")
    if schedule_datetime:
        print(f"[*] Fecha y hora programada: {schedule_datetime.strftime('%Y-%m-%d %H:%M')}")
    print(f"==================================================\n", flush=True)

    try:
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                user_data_dir=profile_dir,
                headless=True,
                channel="chrome",
                args=["--disable-blink-features=AutomationControlled"]
            )
            try:
                _install_upload_interceptor(context)
                page = context.pages[0] if context.pages else context.new_page()
                return _publish_single_on_page(
                    page, abs_video_path, caption,
                    auto_click_publish=auto_click_publish,
                    schedule_datetime=schedule_datetime,
                )
            finally:
                try:
                    context.close()
                except Exception:
                    pass
    except Exception as e:
        print(f"[-] Error en publish_to_facebook: {e}", flush=True)
        return {"success": False, "error": str(e)}


def publish_batch_to_facebook(
    items: List[Dict[str, Any]],
    delay_seconds: float = 4.0,
    on_item_start: Optional[Callable[[Dict[str, Any]], None]] = None,
    on_item_done: Optional[Callable[[Dict[str, Any], Dict[str, Any]], None]] = None,
) -> List[Dict[str, Any]]:
    """Publish/schedule multiple Facebook Reels in one persistent Chrome session."""
    if not items:
        return []

    profile_dir = get_profile_dir()
    from playwright.sync_api import sync_playwright

    results: List[Dict[str, Any]] = []
    try:
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                user_data_dir=profile_dir,
                headless=True,
                channel="chrome",
                args=["--disable-blink-features=AutomationControlled"]
            )
            try:
                _install_upload_interceptor(context)
                page = context.pages[0] if context.pages else context.new_page()
                for idx, entry in enumerate(items):
                    if on_item_start:
                        on_item_start(entry)
                    abs_video_path = str(Path(entry["video_path"]).resolve())
                    if not os.path.exists(abs_video_path):
                        res = {"success": False, "error": f"Archivo de video no encontrado: {abs_video_path}"}
                    else:
                        caption = build_caption(entry.get("title") or "", entry.get("description") or "", prefer_short_desc=True)
                        try:
                            res = _publish_single_on_page(
                                page,
                                abs_video_path,
                                caption,
                                auto_click_publish=True,
                                schedule_datetime=entry.get("schedule_datetime"),
                            )
                        except Exception as e:
                            res = {"success": False, "error": str(e)}
                    results.append(res)
                    if on_item_done:
                        on_item_done(entry, res)
                    if idx < len(items) - 1 and delay_seconds > 0:
                        time.sleep(delay_seconds)
            finally:
                try:
                    context.close()
                except Exception:
                    pass
    except Exception as e:
        print(f"[-] Error en publish_batch_to_facebook: {e}", flush=True)
        for entry in items[len(results):]:
            res = {"success": False, "error": str(e)}
            results.append(res)
            if on_item_done:
                on_item_done(entry, res)
    return results


def prepare_post(
    platform: str,
    video_path: str,
    title: str = "",
    description: str = "",
    schedule_datetime: Optional[datetime] = None
) -> Dict[str, Any]:
    plat = platform.lower()
    full_text = build_caption(title, description, prefer_short_desc=("face" in plat))

    if "face" in plat:
        return publish_to_facebook(
            video_path,
            full_text,
            auto_click_publish=True,
            schedule_datetime=schedule_datetime
        )
    return {
        "success": False,
        "error": f"La plataforma {platform} aún no tiene auto-publicador configurado."
    }
