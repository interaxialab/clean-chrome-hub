"""Ed25519 (RFC 8032) на чистом Python — для проверки подписи обновлений без внешних зависимостей.

Хаб использует только verify(): подпись SHA256SUMS релиза проверяется открытым ключом,
зашитым в core/constants.py (UPDATE_SIGNING_PUBKEYS). sign() и public_key_from_seed()
нужны лишь скрипту мейнтейнера tools/sign_release.py, который подписывает релиз
закрытым ключом на его ПК. Реализация следует эталонному коду RFC 8032, раздел 6.

Не для секретов под нагрузкой: операции не константного времени. Для проверки
подписи это не важно, а подпись делается раз за релиз на ПК мейнтейнера."""

import hashlib

_P = 2 ** 255 - 19
_Q = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)

PUBLIC_KEY_BYTES = 32
SIGNATURE_BYTES = 64
SEED_BYTES = 32


def _sha512_int(data):
    return int.from_bytes(hashlib.sha512(data).digest(), 'little')


# Точки в расширенных координатах (X, Y, Z, T): x = X/Z, y = Y/Z, x*y = T/Z.
def _point_add(p1, p2):
    a = (p1[1] - p1[0]) * (p2[1] - p2[0]) % _P
    b = (p1[1] + p1[0]) * (p2[1] + p2[0]) % _P
    c = 2 * p1[3] * p2[3] * _D % _P
    d = 2 * p1[2] * p2[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _point_mul(scalar, point):
    acc = (0, 1, 1, 0)  # нейтральный элемент
    while scalar > 0:
        if scalar & 1:
            acc = _point_add(acc, point)
        point = _point_add(point, point)
        scalar >>= 1
    return acc


def _point_equal(p1, p2):
    if (p1[0] * p2[2] - p2[0] * p1[2]) % _P != 0:
        return False
    return (p1[1] * p2[2] - p2[1] * p1[2]) % _P == 0


def _recover_x(y, sign):
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P)
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


_G_Y = 4 * pow(5, _P - 2, _P) % _P
_G_X = _recover_x(_G_Y, 0)
_G = (_G_X, _G_Y, 1, _G_X * _G_Y % _P)


def _compress(point):
    z_inv = pow(point[2], _P - 2, _P)
    x = point[0] * z_inv % _P
    y = point[1] * z_inv % _P
    return int.to_bytes(y | ((x & 1) << 255), 32, 'little')


def _decompress(data):
    if len(data) != 32:
        return None
    y = int.from_bytes(data, 'little')
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


def _expand_seed(seed):
    if not isinstance(seed, (bytes, bytearray)) or len(seed) != SEED_BYTES:
        raise ValueError('Закрытый ключ Ed25519 должен быть 32 байта.')
    h = hashlib.sha512(bytes(seed)).digest()
    a = int.from_bytes(h[:32], 'little')
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key_from_seed(seed):
    """Открытый ключ (32 байта) из закрытого 32-байтного seed."""
    a, _prefix = _expand_seed(seed)
    return _compress(_point_mul(a, _G))


def sign(seed, message):
    """Подпись (64 байта) сообщения закрытым seed. Используется только tools/sign_release.py."""
    a, prefix = _expand_seed(seed)
    public = _compress(_point_mul(a, _G))
    r = _sha512_int(prefix + message) % _Q
    r_enc = _compress(_point_mul(r, _G))
    h = _sha512_int(r_enc + public + message) % _Q
    s = (r + h * a) % _Q
    return r_enc + int.to_bytes(s, 32, 'little')


def verify(public_key, message, signature):
    """True, только если signature — верная подпись message ключом public_key. Не бросает исключений."""
    try:
        public_key = bytes(public_key)
        signature = bytes(signature)
        message = bytes(message)
    except (TypeError, ValueError):
        return False
    if len(public_key) != PUBLIC_KEY_BYTES or len(signature) != SIGNATURE_BYTES:
        return False
    a_point = _decompress(public_key)
    if a_point is None:
        return False
    r_enc = signature[:32]
    r_point = _decompress(r_enc)
    if r_point is None:
        return False
    s = int.from_bytes(signature[32:], 'little')
    if s >= _Q:  # неканоническая подпись (защита от подделки через s + q)
        return False
    h = _sha512_int(r_enc + public_key + message) % _Q
    return _point_equal(_point_mul(s, _G), _point_add(r_point, _point_mul(h, a_point)))
