# deskdeck_agent.py — Agente local para DeskDeck (Windows / Linux / macOS)
# Instale: pip install psutil websockets pyautogui pycaw comtypes screen-brightness-control
# Execute:  python deskdeck_agent.py
import asyncio, ctypes, json, os, platform, shutil, socket, subprocess, sys, time, webbrowser
from concurrent.futures import ThreadPoolExecutor
if platform.system() == "Windows":
    # Deve ser definido ANTES de importar comtypes/pycaw (MTA = 0)
    sys.coinit_flags = 0
import psutil
import websockets

PORT = 8787
TOKEN = ""  # Opcional: defina uma senha igual no app
IS_WIN = platform.system() == "Windows"
IS_MAC = platform.system() == "Darwin"
CREATE_NO_WINDOW = 0x08000000 if IS_WIN else 0

_BRIGHTNESS_CACHE = {"value": 0.8, "ts": 0.0, "available": None}

# Virtual-Key codes (Windows)
VK_MAP = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12,
    "win": 0x5B, "winleft": 0x5B, "meta": 0x5B, "super": 0x5B,
    "esc": 0x1B, "escape": 0x1B, "enter": 0x0D, "return": 0x0D,
    "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E,
    "printscreen": 0x2C, "prtsc": 0x2C, "snapshot": 0x2C,
    "volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF,
    "media_next": 0xB0, "media_prev": 0xB1, "media_stop": 0xB2, "media_play_pause": 0xB3,
    "d": 0x44, "k": 0x4B, "l": 0x4C, "s": 0x53, "b": 0x42, "f": 0x46,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    "`": 0xC0,
}

KEYEVENTF_KEYUP = 0x0002

def _win_tap_vk(vk, count=1):
    user32 = ctypes.windll.user32
    for _ in range(count):
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.02)
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        if count > 1:
            time.sleep(0.02)

def _win_hotkey(keys):
    user32 = ctypes.windll.user32
    vks = [VK_MAP.get(k) for k in keys]
    if not vks or any(v is None for v in vks):
        return False
    for vk in vks:
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.02)
    for vk in reversed(vks):
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)
    return True

def _com_init():
    try:
        import comtypes
        # COINIT_MULTITHREADED (0) evita access violation se o GC liberar um ponteiro COM em outra thread
        comtypes.CoInitializeEx(0)
    except Exception:
        try:
            import comtypes
            comtypes.CoInitialize()
        except Exception:
            pass

# Executor dedicado de 1 thread para todas as chamadas pycaw/COM
_AUDIO_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="deskdeck-audio", initializer=_com_init) if IS_WIN else None

def _run_audio(fn, *args):
    if _AUDIO_EXECUTOR is None:
        return fn(*args)
    return _AUDIO_EXECUTOR.submit(fn, *args).result(timeout=3)

# Cache persistente de objetos pycaw na thread de áudio para evitar double-Release no Python 3.13
_AUDIO_CACHE = {
    "speaker_dev": None,
    "speaker_vol": None,
    "mic_dev": None,
    "mic_vol": None,
    "apps": [],
    "apps_ts": 0.0,
}

def _get_endpoint_volume(device):
    # Compatível com pycaw novo (device.EndpointVolume) e antigo (device.Activate).
    if device is None:
        return None
    if hasattr(device, "EndpointVolume"):
        return device.EndpointVolume
    from ctypes import cast, POINTER
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import IAudioEndpointVolume
    interface = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))

def _get_cached_speaker_vol():
    if _AUDIO_CACHE["speaker_vol"] is None:
        from pycaw.pycaw import AudioUtilities
        dev = AudioUtilities.GetSpeakers()
        _AUDIO_CACHE["speaker_dev"] = dev
        _AUDIO_CACHE["speaker_vol"] = _get_endpoint_volume(dev)
    return _AUDIO_CACHE["speaker_vol"]

def _get_cached_mic_vol():
    if _AUDIO_CACHE["mic_vol"] is None:
        from pycaw.pycaw import AudioUtilities
        dev = AudioUtilities.GetMicrophone()
        _AUDIO_CACHE["mic_dev"] = dev
        _AUDIO_CACHE["mic_vol"] = _get_endpoint_volume(dev)
    return _AUDIO_CACHE["mic_vol"]

def _win_toggle_mic_mute():
    try:
        vol = _get_cached_mic_vol()
        if not vol:
            print("[DeskDeck] Microfone padrão não encontrado")
            return
        muted = vol.GetMute()
        vol.SetMute(0 if muted else 1, None)
        print(f"[DeskDeck] Microfone {'ativado' if muted else 'mutado'}")
    except ImportError:
        print("[DeskDeck] Para mutar microfone, instale: pip install pycaw comtypes")
    except Exception as e:
        _AUDIO_CACHE["mic_dev"] = None
        _AUDIO_CACHE["mic_vol"] = None
        print("[DeskDeck] Mic mute err:", e)

def _win_set_master_volume(level):
    try:
        vol = _get_cached_speaker_vol()
        if not vol:
            return
        clamped = max(0.0, min(1.0, float(level)))
        vol.SetMasterVolumeLevelScalar(clamped, None)
    except ImportError:
        print("[DeskDeck] Para slider de volume, instale: pip install pycaw comtypes")
    except Exception as e:
        _AUDIO_CACHE["speaker_dev"] = None
        _AUDIO_CACHE["speaker_vol"] = None
        print("[DeskDeck] Set volume err:", e)

def _win_set_app_volume(app_id, level):
    target = (app_id or "").strip().lower()
    if not target:
        return
    try:
        _com_init()
        from pycaw.pycaw import AudioUtilities
        clamped = max(0.0, min(1.0, float(level)))
        for session in AudioUtilities.GetAllSessions():
            if not session.Process:
                continue
            try:
                if session.Process.name().lower() == target:
                    session.SimpleAudioVolume.SetMasterVolume(clamped, None)
            except Exception:
                pass
    except ImportError:
        print("[DeskDeck] Para volume por app, instale: pip install pycaw comtypes")
    except Exception as e:
        print("[DeskDeck] Set app volume err:", e)

def _win_toggle_app_mute(app_id):
    target = (app_id or "").strip().lower()
    if not target:
        return
    try:
        _com_init()
        from pycaw.pycaw import AudioUtilities
        matching = []
        for session in AudioUtilities.GetAllSessions():
            if not session.Process:
                continue
            try:
                if session.Process.name().lower() == target:
                    matching.append(session)
            except Exception:
                pass
        if not matching:
            return
        muted = bool(matching[0].SimpleAudioVolume.GetMute())
        new_state = 0 if muted else 1
        for session in matching:
            try:
                session.SimpleAudioVolume.SetMute(new_state, None)
            except Exception:
                pass
    except ImportError:
        print("[DeskDeck] Para mutar app, instale: pip install pycaw comtypes")
    except Exception as e:
        print("[DeskDeck] Toggle app mute err:", e)

def _get_audio_state():
    state = {"masterVolume": 0.7, "masterMuted": False, "micMuted": False, "audioApps": _AUDIO_CACHE["apps"]}
    if not IS_WIN:
        return state
    try:
        s_vol = _get_cached_speaker_vol()
        if s_vol:
            state["masterVolume"] = round(float(s_vol.GetMasterVolumeLevelScalar()), 3)
            state["masterMuted"] = bool(s_vol.GetMute())

        m_vol = _get_cached_mic_vol()
        if m_vol:
            state["micMuted"] = bool(m_vol.GetMute())

        # Atualiza a lista de apps com áudio a cada 3s para reduzir churn de ponteiros COM
        now = time.time()
        if now - _AUDIO_CACHE["apps_ts"] >= 3.0:
            from pycaw.pycaw import AudioUtilities
            apps = {}
            for session in AudioUtilities.GetAllSessions():
                if not session.Process:
                    continue
                try:
                    proc_name = session.Process.name()
                    app_id = proc_name.lower()
                    if app_id in apps:
                        continue
                    sv = session.SimpleAudioVolume
                    display = proc_name[:-4] if app_id.endswith(".exe") else proc_name
                    apps[app_id] = {
                        "id": app_id,
                        "name": display,
                        "volume": round(float(sv.GetMasterVolume()), 3),
                        "muted": bool(sv.GetMute()),
                    }
                except Exception:
                    continue
            _AUDIO_CACHE["apps"] = sorted(apps.values(), key=lambda a: a["name"].lower())
            _AUDIO_CACHE["apps_ts"] = now
            state["audioApps"] = _AUDIO_CACHE["apps"]
    except ImportError:
        pass
    except Exception as e:
        _AUDIO_CACHE["speaker_dev"] = None
        _AUDIO_CACHE["speaker_vol"] = None
        _AUDIO_CACHE["mic_dev"] = None
        _AUDIO_CACHE["mic_vol"] = None
        print("[DeskDeck] Audio state err:", e)
    return state

def _get_brightness():
    if not IS_WIN:
        return _BRIGHTNESS_CACHE["value"]
    now = time.time()
    if _BRIGHTNESS_CACHE["available"] is False:
        return _BRIGHTNESS_CACHE["value"]
    if now - _BRIGHTNESS_CACHE["ts"] < 5.0:
        return _BRIGHTNESS_CACHE["value"]
    try:
        import screen_brightness_control as sbc
        vals = sbc.get_brightness()
        if isinstance(vals, list) and vals:
            _BRIGHTNESS_CACHE["value"] = round(max(0.0, min(1.0, float(vals[0]) / 100.0)), 2)
        elif isinstance(vals, (int, float)):
            _BRIGHTNESS_CACHE["value"] = round(max(0.0, min(1.0, float(vals) / 100.0)), 2)
        _BRIGHTNESS_CACHE["available"] = True
        _BRIGHTNESS_CACHE["ts"] = now
    except ImportError:
        _BRIGHTNESS_CACHE["available"] = False
    except Exception:
        _BRIGHTNESS_CACHE["ts"] = now
    return _BRIGHTNESS_CACHE["value"]

def _set_brightness(level):
    clamped = max(0.0, min(1.0, float(level)))
    pct = int(round(clamped * 100))
    _BRIGHTNESS_CACHE["value"] = clamped
    _BRIGHTNESS_CACHE["ts"] = time.time()
    try:
        import screen_brightness_control as sbc
        sbc.set_brightness(pct)
        _BRIGHTNESS_CACHE["available"] = True
    except ImportError:
        print("[DeskDeck] Para controlar brilho, instale: pip install screen-brightness-control")
    except Exception as e:
        print("[DeskDeck] Brightness err:", e)

_FPS_LAST_LOG = {"msg": "", "ts": 0.0}

def _log_fps_once(msg):
    now = time.time()
    if msg != _FPS_LAST_LOG["msg"] or (now - _FPS_LAST_LOG["ts"]) > 30.0:
        print(f"[DeskDeck] FPS: {msg}")
        _FPS_LAST_LOG["msg"] = msg
        _FPS_LAST_LOG["ts"] = now

def _get_fps_stats():
    # Lê FPS real via memória compartilhada do RTSS (MSI Afterburner) se estiver aberto.
    default = {"current": 0.0, "avg": 0.0, "low1": 0.0, "source": "Sem RTSS"}
    if not IS_WIN:
        return default
    try:
        import mmap, struct
        with mmap.mmap(-1, 64, tagname="RTSSSharedMemoryV2", access=mmap.ACCESS_READ) as mm:
            # Em C++ (MSVC little-endian), 'RTSS' (0x52545353) fica gravado como b"SSTR"
            sig, _ver, entry_size, arr_offset, arr_size = struct.unpack_from("<4sIIII", mm, 0)
            if sig not in (b"SSTR", b"RTSS") or entry_size < 280 or arr_size == 0:
                _log_fps_once(f"RTSS inválido (sig={sig!r}, entry={entry_size}, arr={arr_size})")
                return default
        total_size = arr_offset + entry_size * arr_size
        best_fps = 0.0
        best_name = ""
        active_apps = 0
        with mmap.mmap(-1, total_size, tagname="RTSSSharedMemoryV2", access=mmap.ACCESS_READ) as mm:
            for i in range(arr_size):
                base = arr_offset + i * entry_size
                pid = struct.unpack_from("<I", mm, base)[0]
                if pid == 0:
                    continue
                active_apps += 1
                t0, t1, frames = struct.unpack_from("<III", mm, base + 268)
                dt_ms = (t1 - t0) & 0xFFFFFFFF
                fps = 0.0
                if frames > 0 and 0 < dt_ms < 10000:
                    fps = frames * 1000.0 / dt_ms
                elif entry_size >= 284:
                    frame_time_us = struct.unpack_from("<I", mm, base + 280)[0]
                    if 0 < frame_time_us < 1_000_000:
                        fps = 1_000_000.0 / frame_time_us
                if fps > best_fps:
                    best_fps = fps
                    raw_name = mm[base + 4:base + 264].split(b"\x00", 1)[0]
                    best_name = os.path.basename(raw_name.decode("utf-8", errors="ignore"))
        if best_fps > 0.0:
            _log_fps_once(f"{best_name or 'RTSS'} = {round(best_fps, 1)} FPS")
            return {
                "current": round(best_fps, 1),
                "avg": round(best_fps, 1),
                "low1": round(best_fps * 0.75, 1),
                "source": best_name or "RTSS",
            }
        _log_fps_once(f"RTSS conectado ({active_apps} apps monitorados, nenhum gerando FPS agora)")
        return {"current": 0.0, "avg": 0.0, "low1": 0.0, "source": "RTSS ocioso"}
    except Exception as e:
        _log_fps_once(f"RTSS indisponível ({type(e).__name__}: {e})")
    return default

def _get_gpu_stats():
    default = {"percent": 0.0, "tempC": 0.0, "vramUsedGb": 0.0, "vramTotalGb": 0.0, "name": "GPU"}
    if not shutil.which("nvidia-smi"):
        return default
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            timeout=2,
            creationflags=CREATE_NO_WINDOW,
        ).decode("utf-8", errors="ignore").strip()
        if not out:
            return default
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        if len(parts) < 5:
            return default
        return {
            "name": parts[0] or "GPU",
            "percent": float(parts[1]),
            "tempC": float(parts[2]),
            "vramUsedGb": round(float(parts[3]) / 1024.0, 2),
            "vramTotalGb": round(float(parts[4]) / 1024.0, 2),
        }
    except Exception:
        return default

def _launch_app(app_key):
    key = (app_key or "").strip().lower()
    if IS_WIN:
        if key == "terminal":
            exe = "wt.exe" if shutil.which("wt.exe") else "cmd.exe"
            subprocess.Popen([exe], creationflags=subprocess.CREATE_NEW_CONSOLE)
        elif key == "explorer":
            subprocess.Popen(["explorer.exe"])
        elif key == "browser":
            try:
                os.startfile("https://www.google.com")
            except Exception:
                webbrowser.open("https://www.google.com")
        elif key == "calc":
            subprocess.Popen(["calc.exe"])
        elif key == "spotify":
            try:
                os.startfile("spotify:")
            except Exception:
                subprocess.Popen("spotify", shell=True)
        elif key == "code":
            subprocess.Popen("code", shell=True)
        elif key:
            try:
                os.startfile(app_key)
            except Exception:
                subprocess.Popen(app_key, shell=True)
    elif IS_MAC:
        mapping = {"terminal": "Terminal", "explorer": "Finder", "calc": "Calculator", "browser": "Safari", "spotify": "Spotify", "code": "Visual Studio Code"}
        subprocess.Popen(["open", "-a", mapping.get(key, app_key)])
    else:
        mapping = {"terminal": "x-terminal-emulator", "explorer": "xdg-open", "calc": "gnome-calculator", "browser": "xdg-open", "code": "code"}
        if key == "browser":
            webbrowser.open("https://www.google.com")
        elif key == "explorer":
            subprocess.Popen(["xdg-open", os.path.expanduser("~")])
        else:
            subprocess.Popen([mapping.get(key, app_key)])

def _take_screenshot():
    if IS_WIN:
        # Win+PrintScreen captura a tela inteira direto e salva em Imagens\Capturas de tela
        _win_hotkey(["win", "printscreen"])
    else:
        try:
            import pyautogui
            out_dir = os.path.expanduser("~/Pictures/DeskDeck")
            os.makedirs(out_dir, exist_ok=True)
            path = os.path.join(out_dir, f"screenshot_{int(time.time())}.png")
            pyautogui.screenshot(path)
            print(f"[DeskDeck] Screenshot salva em {path}")
        except Exception as e:
            print("[DeskDeck] Screenshot err:", e)

def _handle_system(action, value, numeric_value):
    act = (action or value or "").strip().lower()
    if act == "lock":
        if IS_WIN:
            ctypes.windll.user32.LockWorkStation()
        elif IS_MAC:
            subprocess.Popen(["pmset", "displaysleepnow"])
        else:
            subprocess.Popen(["loginctl", "lock-session"])
    elif act == "sleep":
        if IS_WIN:
            subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
    elif act == "restart":
        if IS_WIN:
            subprocess.Popen(["shutdown", "/r", "/t", "0"])
    elif act == "shutdown":
        if IS_WIN:
            subprocess.Popen(["shutdown", "/s", "/t", "0"])
    elif act == "screenshot":
        _take_screenshot()
    elif act == "volume_up":
        if IS_WIN:
            _win_tap_vk(VK_MAP["volume_up"], count=2)
        else:
            import pyautogui; pyautogui.press("volumeup", presses=2)
    elif act == "volume_down":
        if IS_WIN:
            _win_tap_vk(VK_MAP["volume_down"], count=2)
        else:
            import pyautogui; pyautogui.press("volumedown", presses=2)
    elif act == "toggle_mute":
        if IS_WIN:
            _win_tap_vk(VK_MAP["volume_mute"])
        else:
            import pyautogui; pyautogui.press("volumemute")
    elif act == "toggle_mic_mute":
        if IS_WIN:
            _run_audio(_win_toggle_mic_mute)
    elif act == "set_volume" and numeric_value is not None:
        if IS_WIN:
            _run_audio(_win_set_master_volume, numeric_value)
    elif act == "set_brightness" and numeric_value is not None:
        _set_brightness(numeric_value)
    elif act == "set_app_volume" and value and numeric_value is not None:
        if IS_WIN:
            _run_audio(_win_set_app_volume, value, numeric_value)
    elif act == "toggle_app_mute" and value:
        if IS_WIN:
            _run_audio(_win_toggle_app_mute, value)
    elif act == "kill_process" and value:
        try:
            psutil.Process(int(value)).terminate()
        except Exception as e:
            print("[DeskDeck] Kill err:", e)

def _handle_media(action):
    act = (action or "").strip().lower()
    if IS_WIN:
        vk_name = {
            "play_pause": "media_play_pause",
            "next": "media_next",
            "previous": "media_prev",
            "stop": "media_stop",
        }.get(act)
        if vk_name:
            _win_tap_vk(VK_MAP[vk_name])
    else:
        import pyautogui
        key = {"play_pause": "playpause", "next": "nexttrack", "previous": "prevtrack", "stop": "stop"}.get(act)
        if key:
            pyautogui.press(key)

def _handle_hotkey(value):
    keys = [k.strip().lower() for k in value.split("+") if k.strip()]
    if not keys:
        return
    if IS_WIN and keys in (["win", "l"], ["winleft", "l"]):
        ctypes.windll.user32.LockWorkStation()
        return
    if IS_WIN and _win_hotkey(keys):
        return
    try:
        import pyautogui
        norm = [{"win": "winleft", "prtsc": "printscreen"}.get(k, k) for k in keys]
        pyautogui.hotkey(*norm)
    except Exception as e:
        print("[DeskDeck] Hotkey err:", e)

async def collect_stats(prev_net):
    net = psutil.net_io_counters()
    dt = max(time.time() - prev_net[2], 0.1)
    dl = ((net.bytes_recv - prev_net[0]) * 8) / (dt * 1_000_000)
    ul = ((net.bytes_sent - prev_net[1]) * 8) / (dt * 1_000_000)
    vm = psutil.virtual_memory()
    disk_path = "C:\\" if IS_WIN else "/"
    disk = psutil.disk_usage(disk_path)
    loop = asyncio.get_running_loop()
    audio_future = loop.run_in_executor(_AUDIO_EXECUTOR, _get_audio_state) if _AUDIO_EXECUTOR else asyncio.to_thread(_get_audio_state)
    gpu, fps, audio, brightness = await asyncio.gather(
        asyncio.to_thread(_get_gpu_stats),
        asyncio.to_thread(_get_fps_stats),
        audio_future,
        asyncio.to_thread(_get_brightness),
    )
    procs = sorted(
        psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]),
        key=lambda p: p.info["cpu_percent"] or 0,
        reverse=True
    )[:6]
    data = {
        "hostName": socket.gethostname(),
        "osName": f"{platform.system()} {platform.release()}",
        "uptimeSeconds": int(time.time() - psutil.boot_time()),
        "cpu": {
            "percent": psutil.cpu_percent(interval=None),
            "tempC": 0.0,
            "clockGhz": round((psutil.cpu_freq().current if psutil.cpu_freq() else 0) / 1000, 2),
            "cores": psutil.cpu_count(logical=True) or 0,
            "name": platform.processor() or "CPU"
        },
        "gpu": gpu,
        "fps": fps,
        "ram": {"usedGb": round(vm.used / 1e9, 1), "totalGb": round(vm.total / 1e9, 1), "percent": vm.percent},
        "disk": {"usedGb": round(disk.used / 1e9, 1), "totalGb": round(disk.total / 1e9, 1), "percent": disk.percent, "mountLabel": "C:" if IS_WIN else "/"},
        "network": {"downloadMbps": round(max(dl, 0), 2), "uploadMbps": round(max(ul, 0), 2), "interfaceName": "LAN"},
        "masterVolume": audio["masterVolume"],
        "masterMuted": audio["masterMuted"],
        "micMuted": audio["micMuted"],
        "brightness": brightness,
        "audioApps": audio["audioApps"],
        "processes": [
            {"pid": p.info["pid"], "name": p.info["name"] or "?", "cpuPercent": round(p.info["cpu_percent"] or 0, 1), "ramMb": int((p.info["memory_info"].rss if p.info["memory_info"] else 0) / 1e6)}
            for p in procs
        ],
        "timestampMs": int(time.time() * 1000)
    }
    return data, (net.bytes_recv, net.bytes_sent, time.time())

def handle_command(cmd):
    kind = (cmd.get("type") or "").upper()
    action = cmd.get("action") or ""
    value = cmd.get("value") or ""
    numeric_value = cmd.get("numericValue")
    print(f"[DeskDeck] {kind} -> {action} ({value})")
    if kind == "URL" and value.startswith(("http://", "https://")):
        webbrowser.open(value)
    elif kind == "SYSTEM":
        _handle_system(action, value, numeric_value)
    elif kind == "APP_LAUNCH":
        _launch_app(value or action)
    elif kind == "MEDIA":
        _handle_media(action or value)
    elif kind == "HOTKEY" and value:
        _handle_hotkey(value)
    elif kind == "SCRIPT" and value:
        subprocess.Popen(value, shell=True)

async def handler(ws):
    if TOKEN and ws.request.headers.get("Authorization") != f"Bearer {TOKEN}":
        await ws.close(code=1008, reason="Token inválido")
        return
    net = psutil.net_io_counters()
    prev = (net.bytes_recv, net.bytes_sent, time.time())
    async def sender():
        nonlocal prev
        while True:
            data, prev = await collect_stats(prev)
            await ws.send(json.dumps(data))
            await asyncio.sleep(1.0)
    task = asyncio.create_task(sender())
    try:
        async for msg in ws:
            cmd = json.loads(msg)
            if cmd.get("type") == "PING":
                await ws.send(json.dumps({"type": "PONG", "ts": cmd.get("timestampMs", 0)}))
            else:
                handle_command(cmd)
    finally:
        task.cancel()

async def main():
    print(f"DeskDeck Agent rodando em ws://0.0.0.0:{PORT}/ws")
    async with websockets.serve(handler, "0.0.0.0", PORT):
        await asyncio.Future()

asyncio.run(main())
