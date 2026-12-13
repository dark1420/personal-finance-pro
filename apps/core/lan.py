"""Адреса компьютера в домашней сети (для входа с телефона)."""
import socket


def local_ips() -> list[str]:
    """Локальные IPv4-адреса компьютера (без 127.x и служебных 169.254.x)."""
    found = []
    try:  # адрес основного сетевого интерфейса, без отправки данных
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    out = []
    for ip in found:
        if ip not in out and not ip.startswith(("127.", "169.254.", "0.")):
            out.append(ip)
    return out
