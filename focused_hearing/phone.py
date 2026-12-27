"""What a phone needs: an encrypted address on the local network, a key, and the browser's model runtime."""
import datetime
import hashlib
import ipaddress
import os
import secrets
import urllib.request

from .ear import HOME

ORT = "1.31.1"
FILES = {                                                  # ONNX Runtime Web (MIT), checked against these hashes
    "ort.wasm.min.mjs": "c21d9c326d453a4a61398270c804d5979e118540597cb0c07f7b3d64e6098234",
    "ort-wasm-simd-threaded.mjs": "30ed0b5cd1182ede931fea448afb567d4dc705ec957af09f108a2be5f770dac3",
    "ort-wasm-simd-threaded.wasm": "4b884c203b0fa48d057be3332c65513ff85aa3c5bddd6946acc0fab7ecda001d",
}


def addresses():
    """This computer's addresses on the local network, the likeliest first. VPNs and virtual machines are left out:
    a phone cannot reach those."""
    import ifaddr
    found = []
    for card in ifaddr.get_adapters():
        name = f"{card.name} {card.nice_name}".lower()
        if any(k in name for k in ("tun", "tap", "docker", "bridge", "veth", "vethernet", "virtual", "vmnet", "tailscale", "wireguard")):
            continue
        for ip in card.ips:
            if ip.is_IPv4 and ipaddress.ip_address(ip.ip).is_private and not ip.ip.startswith(("127.", "169.254.")):
                found.append(ip.ip)
    return sorted(set(found), key=lambda a: (not a.startswith("192.168."), not a.startswith("10."), a))


def certificate(names):
    """A certificate made here, for this computer. The phone will warn that it does not know it: compare the code."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    folder = HOME / "phone"
    folder.mkdir(parents=True, exist_ok=True)
    cert_file, key_file, for_file = folder / "cert.pem", folder / "key.pem", folder / "names.txt"
    now = datetime.datetime.now(datetime.timezone.utc)
    if cert_file.exists() and key_file.exists() and for_file.exists() and for_file.read_text() == ",".join(names):
        cert = x509.load_pem_x509_certificate(cert_file.read_bytes())
        if cert.not_valid_after_utc > now + datetime.timedelta(days=7):
            return cert_file, key_file, cert.fingerprint(hashes.SHA256()).hex()
    private = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Focused Hearing on this computer")])
    other = [x509.IPAddress(ipaddress.ip_address(n)) for n in names if n[0].isdigit()] + [x509.DNSName("localhost")]
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(private.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365)).add_extension(x509.SubjectAlternativeName(other), False)
            .add_extension(x509.BasicConstraints(False, None), True).sign(private, hashes.SHA256()))
    with open(os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
        f.write(private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    for_file.write_text(",".join(names))
    return cert_file, key_file, cert.fingerprint(hashes.SHA256()).hex()


def new_key():
    return secrets.token_urlsafe(18)


def runtime(download=True):
    """The folder with ONNX Runtime for the browser, fetched once (13 MB). None if it is not there."""
    folder = HOME / f"onnxruntime-web-{ORT}"
    for name, known in FILES.items():
        file = folder / name
        if file.exists() and hashlib.sha256(file.read_bytes()).hexdigest() == known:
            continue
        if not download:
            return None
        folder.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(f"https://cdn.jsdelivr.net/npm/onnxruntime-web@{ORT}/dist/{name}", timeout=60) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != known:
            raise RuntimeError(f"{name} is not the file we expected, so it was not used.")
        file.write_bytes(data)
    return folder
