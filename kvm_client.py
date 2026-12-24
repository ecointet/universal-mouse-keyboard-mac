#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kvm_client.py — À LANCER SUR LE MAC PRO (celui de gauche).

Reçoit le clavier/souris du Mac perso et les injecte localement.
Ne capture rien (ce n'est pas un keylogger). Il ne fait qu'injecter.

Rôle réseau : ce script SE CONNECTE au Mac perso.
Usage :  python3 kvm_client.py <IP_DU_MAC_PERSO> [port]

Permission requise sur CE Mac : Accessibilité pour le Terminal.
"""

import sys
import socket
import json

from Quartz import (
    CGEventCreateMouseEvent, CGEventCreateKeyboardEvent,
    CGEventCreateScrollWheelEvent, CGEventPost, CGEventSetFlags,
    CGWarpMouseCursorPosition, CGMainDisplayID, CGDisplayBounds,
)

# --- Constantes ---
kCGHIDEventTap = 0
kCGEventLeftMouseDown = 1
kCGEventLeftMouseUp = 2
kCGEventRightMouseDown = 3
kCGEventRightMouseUp = 4
kCGEventMouseMoved = 5
kCGEventLeftMouseDragged = 6
kCGEventRightMouseDragged = 7
kCGEventOtherMouseDown = 25
kCGEventOtherMouseUp = 26
kCGEventOtherMouseDragged = 27
kCGScrollEventUnitLine = 1

# --- État ---
_b = CGDisplayBounds(CGMainDisplayID())
W = float(_b.size.width)
H = float(_b.size.height)
st = {"vx": W / 2, "vy": H / 2, "flags": 0, "active": False,
      "left": False, "right": False, "other": False}
sock = None


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def post_move():
    if st["left"]:
        t, b = kCGEventLeftMouseDragged, 0
    elif st["right"]:
        t, b = kCGEventRightMouseDragged, 1
    elif st["other"]:
        t, b = kCGEventOtherMouseDragged, 2
    else:
        t, b = kCGEventMouseMoved, 0
    ev = CGEventCreateMouseEvent(None, t, (st["vx"], st["vy"]), b)
    CGEventSetFlags(ev, st["flags"])
    CGEventPost(kCGHIDEventTap, ev)


def post_button(btn, down):
    if btn == 0:
        t = kCGEventLeftMouseDown if down else kCGEventLeftMouseUp
        st["left"] = down
    elif btn == 1:
        t = kCGEventRightMouseDown if down else kCGEventRightMouseUp
        st["right"] = down
    else:
        t = kCGEventOtherMouseDown if down else kCGEventOtherMouseUp
        st["other"] = down
    ev = CGEventCreateMouseEvent(None, t, (st["vx"], st["vy"]), btn)
    CGEventSetFlags(ev, st["flags"])
    CGEventPost(kCGHIDEventTap, ev)


def post_key(code, down):
    ev = CGEventCreateKeyboardEvent(None, code, down)
    CGEventSetFlags(ev, st["flags"])
    CGEventPost(kCGHIDEventTap, ev)


def post_scroll(a1, a2):
    ev = CGEventCreateScrollWheelEvent(None, kCGScrollEventUnitLine, 2, a1, a2)
    CGEventPost(kCGHIDEventTap, ev)


def send_back():
    yf = st["vy"] / H
    try:
        sock.sendall((json.dumps({"t": "back", "yf": yf}) + "\n").encode())
    except OSError:
        pass
    st["active"] = False


def handle(msg):
    t = msg.get("t")
    if t == "enter":
        st["vy"] = msg["yf"] * H
        st["vx"] = W - 2
        st["active"] = True
        CGWarpMouseCursorPosition((st["vx"], st["vy"]))
        post_move()
    elif t == "m" and st["active"]:
        st["flags"] = msg["f"]
        dx, dy = msg["dx"], msg["dy"]
        newx = st["vx"] + dx
        st["vx"] = clamp(newx, 0, W - 1)
        st["vy"] = clamp(st["vy"] + dy, 0, H - 1)
        post_move()
        # sortie par le bord DROIT -> on rend la main au Mac perso
        if newx >= W - 1 and dx > 0:
            send_back()
    elif t == "b" and st["active"]:
        st["flags"] = msg["f"]
        post_button(msg["btn"], msg["down"])
    elif t == "s" and st["active"]:
        post_scroll(msg["a1"], msg["a2"])
    elif t == "k" and st["active"]:
        st["flags"] = msg["f"]
        post_key(msg["code"], msg["down"])
    elif t == "f":
        st["flags"] = msg["f"]


def main():
    global sock
    if len(sys.argv) < 2:
        print("Usage : python3 kvm_client.py <IP_DU_MAC_PERSO> [port]")
        sys.exit(1)
    host = sys.argv[1]
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 7001

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.connect((host, port))
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    print(f"Écran pro : {int(W)}x{int(H)}")
    print(f"Connecté au Mac perso {host}:{port}. En attente d'événements…")

    buf = b""
    while True:
        data = sock.recv(4096)
        if not data:
            break
        buf += data
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            if not line.strip():
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            try:
                handle(msg)
            except Exception as e:
                print("Erreur injection :", e)
    print("Connexion fermée.")


if __name__ == "__main__":
    main()
