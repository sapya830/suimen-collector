"""/m 用のアプリアイコン(PNG)を生成する（依存なし: numpy+zlib）。2026-12-10
紺の地に白い波2本と6色の艇の点。出力: frontend/m-icon-192.png, m-icon-512.png
"""
import struct, zlib
from pathlib import Path
import numpy as np

LANE = [(255, 255, 255), (34, 34, 34), (229, 57, 53), (30, 99, 214), (242, 194, 0), (46, 158, 68)]


def icon(n):
    y, x = np.mgrid[0:n, 0:n] / n
    img = np.zeros((n, n, 3), float)
    img[:] = (11, 61, 110)  # 紺（maskable 用に全面塗り）
    for k, (amp, base, w) in enumerate([(0.035, 0.62, 0.035), (0.035, 0.74, 0.03)]):
        wave = base + amp * np.sin(x * 2 * np.pi * 2 + k)
        m = (np.abs(y - wave) < w / 2) & (x > 0.14) & (x < 0.86)
        img[m] = (255, 255, 255) if k == 0 else (150, 190, 230)
    for i, c in enumerate(LANE):  # 6艇の点
        cx, cy, r = 0.22 + i * 0.112, 0.40 - 0.03 * np.sin(i), 0.042
        m = (x - cx) ** 2 + (y - cy) ** 2 < r ** 2
        edge = ((x - cx) ** 2 + (y - cy) ** 2 < (r + 0.008) ** 2) & ~m
        img[edge] = (255, 255, 255)
        img[m] = c
    return img.astype(np.uint8)


def png(arr, path):
    h, w, _ = arr.shape
    raw = b"".join(b"\x00" + arr[i].tobytes() for i in range(h))
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    Path(path).write_bytes(data)


for n in (192, 512):
    png(icon(n), f"frontend/m-icon-{n}.png")
print("ok")
