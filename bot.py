"""Recoge el zip de Radares BBS enviado al bot de Telegram, lo comprueba y lo publica."""
import hashlib, io, json, os, re, subprocess, sys, urllib.error, urllib.parse, urllib.request, zipfile

CLAVE = os.environ.get("TELEGRAM_BOT", "").strip()
API = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
ZIP, VERSION, DUENO, LICENCIA = "Radares_BBS_APPs.zip", "version.json", "propietario.txt", "Licencia_BBS.pdf"
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
AYUDA = "Envíame el archivo Radares_BBS_APPs.zip y lo publico para la app."


class Rechazado(Exception):
    pass


def api(metodo, **datos):
    cuerpo = urllib.parse.urlencode(datos).encode()
    with urllib.request.urlopen(f"{API}/bot{CLAVE}/{metodo}", cuerpo, timeout=60) as r:
        return json.load(r)["result"]


def bajar(documento):
    nombre = documento.get("file_name") or "un archivo sin nombre"
    if not nombre.lower().endswith(".zip"):
        raise Rechazado(f"Me has enviado {nombre}. Necesito el zip original, {ZIP}, sin descomprimir.")
    if documento.get("file_size", 0) > 15_000_000:
        raise Rechazado("El archivo es demasiado grande.")
    ruta = api("getFile", file_id=documento["file_id"])["file_path"]
    with urllib.request.urlopen(f"{API}/file/bot{CLAVE}/{urllib.parse.quote(ruta)}", timeout=120) as r:
        return r.read()


def comprobar(datos):
    """Solo pasa el zip de Radares BBS para APPs: ninguna otra base se puede publicar aquí."""
    try:
        z = zipfile.ZipFile(io.BytesIO(datos))
        z.setpassword(b"radaresbbs")
        entradas = z.infolist()
        bases = [e for e in entradas if e.filename.endswith("APPs.txt")]
        if len(bases) != 1 or len(entradas) > 10 or sum(e.file_size for e in entradas) > 60_000_000:
            raise Rechazado(f"Este zip no es el de Radares BBS para APPs. Necesito {ZIP}.")
        texto = z.read(bases[0]).decode("utf-8", "replace")
        licencia = next((z.read(e) for e in entradas if e.filename.endswith(LICENCIA)), None)
    except Rechazado:
        raise
    except Exception:
        raise Rechazado(f"No puedo abrir ese zip: está dañado o no es el de Radares BBS. Necesito {ZIP}, tal como lo publican.")
    f = re.search(r"Radares BBS.*?(\d{1,2}) de (\w+) de (\d{4})(?: a las (\d{1,2}):(\d{2}))?", texto[:600])
    if not f or f[2].lower() not in MESES:
        raise Rechazado("No encuentro la fecha de Radares BBS dentro del archivo.")
    fecha = f"{f[3]}-{MESES.index(f[2].lower()) + 1:02}-{int(f[1]):02} {int(f[4] or 0):02}:{f[5] or '00'}"
    radares = len(re.findall(r"^-?\d+\.?\d*,\d+\.?\d*,.*;.*\bBBS\b", texto, re.M))
    if radares < 5000:
        raise Rechazado(f"Solo tiene {radares} radares: parece incompleto.")
    return {"origen": "Radares BBS", "fecha": fecha, "radares": radares, "archivo": ZIP,
            "sha256": hashlib.sha256(datos).hexdigest()}, licencia


def git(*orden):
    subprocess.run(["git", *orden], check=True)


def publicar(datos):
    nueva, licencia = comprobar(datos)
    actual = json.load(open(VERSION, encoding="utf-8")) if os.path.exists(VERSION) else {"fecha": ""}
    if nueva["fecha"] <= actual["fecha"]:
        raise Rechazado(f"Ya está publicada la versión del {actual['fecha']}; esta es del {nueva['fecha']}.")
    with open(ZIP, "wb") as f:
        f.write(datos)
    if licencia:
        with open(LICENCIA, "wb") as f:
            f.write(licencia)
    with open(VERSION, "w", encoding="utf-8") as f:
        json.dump(nueva, f, ensure_ascii=False, indent=2)
    git("add", ZIP, VERSION, *([LICENCIA] if licencia else []))
    git("commit", "-m", f"Radares BBS {nueva['fecha']}")
    git("push")
    return f"Publicada: Radares BBS del {nueva['fecha']}, {nueva['radares']} radares."


def es_dueno(chat):
    """El primero que escribió al bot es el único al que obedece. Se guarda cifrado con la clave del bot."""
    marca = hashlib.sha256(f"{CLAVE}:{chat}".encode()).hexdigest()
    if not os.path.exists(DUENO):
        with open(DUENO, "w") as f:
            f.write(marca + "\n")
        git("add", DUENO)
        git("commit", "-m", "Propietario del bot")
        git("push")
    return open(DUENO).read().strip() == marca


def main():
    if not CLAVE:
        print("::notice::Falta el secreto TELEGRAM_BOT")
        return
    cola = api("getWebhookInfo")
    print("En cola:", cola.get("pending_update_count"), "· filtro:", cola.get("allowed_updates"), "· webhook:", bool(cola.get("url")))
    mensajes = api("getUpdates", timeout=20, allowed_updates='["message"]')
    print(f"@{api('getMe')['username']}: {len(mensajes)} mensajes pendientes")
    for u in mensajes:
        m = u.get("message") or {}
        chat = m.get("chat") or {}
        if chat.get("type") == "private" and es_dueno(chat["id"]):
            try:
                respuesta = publicar(bajar(m["document"])) if "document" in m else AYUDA
            except Rechazado as e:
                respuesta = f"No publicado. {e}"
            print(respuesta)
            api("sendMessage", chat_id=chat["id"], text=respuesta)
        # Visto: Telegram no lo vuelve a entregar. Si algo falla antes, se reintenta en la siguiente pasada
        api("getUpdates", offset=u["update_id"] + 1, limit=1, timeout=0)


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as e:
        sys.exit(f"Telegram ha respondido {e.code}")
