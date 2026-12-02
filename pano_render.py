# -*- coding: utf-8 -*-
"""
/***************************************************************************
 Panorama Viewer NG - render a panorama view straight from the image file
                                 A QGIS plugin
        copyright            : (C) 2026 by Theo Gatsios
        email                : theogat@protonmail.com
 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 3 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/

Used by annotation: instead of grabbing the viewer widget (black for WebGL,
and the screenshot fallback can catch the wrong area or an older frame),
the frozen frame is rendered from the equirectangular image with the exact
yaw / pitch / hfov the viewer reports. Same projection as canvas_pano.js,
which follows Pannellum's conventions (yaw 0 = image centre, positive to
the right; pitch positive up; hfov = horizontal field of view).
"""

import os

from qgis.PyQt.QtGui import QImage

try:
    import numpy as np
except ImportError:  # pragma: no cover - QGIS ships numpy
    np = None

MAX_SRC_WIDTH = 8192
_cache = {"key": None, "arr": None}


def available():
    return np is not None


def _source_array(path):
    """Panorama as an (H, W, 4) uint8 array, cached by path + mtime + size."""
    st = os.stat(path)
    key = (path, st.st_mtime_ns, st.st_size)
    if _cache["key"] == key:
        return _cache["arr"]
    img = QImage(path)
    if img.isNull():
        raise ValueError("Could not read the panorama image")
    if img.width() > MAX_SRC_WIDTH:
        img = img.scaledToWidth(MAX_SRC_WIDTH)
    img = img.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = img.width(), img.height()
    ptr = img.constBits()
    ptr.setsize(img.sizeInBytes())
    stride = img.bytesPerLine()
    arr = np.frombuffer(ptr, dtype=np.uint8).reshape(h, stride)[:, :w * 4]
    arr = arr.reshape(h, w, 4).copy()
    _cache.update(key=key, arr=arr)
    return arr


def render_view(path, width, height, yaw, pitch, hfov):
    """QImage (width x height) of the view (degrees) into the panorama at path."""
    src = _source_array(path)
    sh, sw = src.shape[:2]
    W, H = int(width), int(height)

    tx = np.tan(np.radians(hfov) / 2.0)
    ty = tx * H / W
    xs = (2.0 * (np.arange(W) + 0.5) / W - 1.0) * tx
    ys = (1.0 - 2.0 * (np.arange(H) + 0.5) / H) * ty
    x, y = np.meshgrid(xs, ys)

    cp, sp = np.cos(np.radians(pitch)), np.sin(np.radians(pitch))
    cy, sy = np.cos(np.radians(yaw)), np.sin(np.radians(yaw))
    y1 = y * cp + sp
    z1 = -y * sp + cp
    x2 = x * cy + z1 * sy
    z2 = -x * sy + z1 * cy
    lon = np.arctan2(x2, z2)
    lat = np.arctan2(y1, np.sqrt(x2 * x2 + z2 * z2))

    u = (lon + np.pi) * (sw / (2 * np.pi)) - 0.5
    v = (np.pi / 2 - lat) * (sh / np.pi) - 0.5
    u0 = np.floor(u).astype(np.int64)
    v0 = np.floor(v).astype(np.int64)
    fu = (u - u0)[..., None]
    fv = (v - v0)[..., None]
    u1 = (u0 + 1) % sw
    u0 = u0 % sw
    v1 = np.clip(v0 + 1, 0, sh - 1)
    v0 = np.clip(v0, 0, sh - 1)

    a = src[v0, u0].astype(np.float32)
    b = src[v0, u1].astype(np.float32)
    c = src[v1, u0].astype(np.float32)
    d = src[v1, u1].astype(np.float32)
    out = (a * (1 - fu) * (1 - fv) + b * fu * (1 - fv) +
           c * (1 - fu) * fv + d * fu * fv + 0.5).astype(np.uint8)
    out[..., 3] = 255
    out = np.ascontiguousarray(out)
    img = QImage(out.data, W, H, W * 4, QImage.Format.Format_RGBA8888)
    return img.copy()  # detach from the numpy buffer
