#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kvm_server.py — À LANCER SUR LE MAC PERSO (celui de droite, avec le clavier/souris).

Capture le clavier et la souris. Tant que le curseur est sur ce Mac, tout reste local.
Quand le curseur est poussé contre le BORD GAUCHE de l'écran, le contrôle bascule
vers le Mac pro : le clavier/souris pilotent l'autre Mac jusqu'à ce que son curseur
ressorte par la droite.

Rôle réseau : ce script ÉCOUTE (listen). Le Mac pro s'y connecte.

Panic / déblocage d'urgence : Ctrl+Alt+Cmd+Échap force le retour local.
Ctrl+C dans le Terminal quitte proprement (réassocie la souris).

Permissions requises sur CE Mac : Accessibilité ET Input Monitoring pour le Terminal.
"""

import sys
import socket
import json
import threading
import queue
import atexit
import signal

import Quartz
from Quartz import (
    CGEventTapCreate, CGEventTapEnable,
    CGEventGetLocation, CGEventGetIntegerValueField, CGEventGetFlags,
    CGAssociateMouseAndMouseCursorPosition, CGWarpMouseCursorPosition,
    CGDisplayHideCursor, CGDisplayShowCursor,
    CGMainDisplayID, CGDisplayBounds,
    CFMachPortCreateRunLoopSource, CFRunLoopGetCurrent, CFRunLoopAddSource,
    CFRunLoopRun, kCFRunLoopCommonModes,
)

# --- Constantes CoreGraphics (définies à la main pour éviter les variations d'import) ---
kCGSessionEventTap = 1
kCGHeadInsertEventTap = 0
kCGEventTapOptionDefault = 0

kCGEventLeftMouseDown = 1
kCGEventLeftMouseUp = 2
kCGEventRightMouseDown = 3
kCGEventRightMouseUp = 4
kCGEventMouseMoved = 5
kCGEventLeftMouseDragged = 6
kCGEventRightMouseDragged = 7
kCGEventKeyDown = 10
kCGEventKeyUp = 11
kCGEventFlagsChanged = 12
kCGEventScrollWheel = 22
kCGEventOtherMouseDown = 25
kCGEventOtherMouseUp = 26
kCGEventOtherMouseDragged = 27
kCGEventTapDisabledByTimeout = 0xFFFFFFFE
kCGEventTapDisabledByUserInput = 0xFFFFFFFF

kCGMouseEventDeltaX = 4
kCGMouseEventDeltaY = 5
kCGMouseEventButtonNumber = 3
kCGKeyboardEventKeycode = 9
kCGScrollWheelEventDeltaAxis1 = 11
kCGScrollWheelEventDeltaAxis2 = 12

FLAG_CTRL = 0x40000
FLAG_ALT = 0x80000
FLAG_CMD = 0x100000
KEY_ESCAPE = 53

MOVE_TYPES = (kCGEventMouseMoved, kCGEventLeftMouseDragged,
              kCGEventRightMouseDragged, kCGEventOtherMouseDragged)
BTN_DOWN = (kCGEventLeftMouseDown, kCGEventRightMouseDown, kCGEventOtherMouseDown)
BTN_UP = (kCGEventLeftMouseUp, kCGEventRightMouseUp, kCGEventOtherMouseUp)

# --- État global ---
mode = "local"                 # "local" ou "remote"
conn = None                    # socket vers le Mac pro
tap = None
_bounds = CGDisplayBounds(CGMainDisplayID())
W = float(_bounds.size.width)
H = float(_bounds.size.height)
sendq = queue.Queue()


def mask(*types):
    m = 0
    for t in types:
        m |= (1 << t)
    return m


def cleanup(*_):
    # Toujours réassocier la souris, sinon elle reste figée après un crash.
    CGAssociateMouseAndMouseCursorPosition(True)
    try:
        CGDisplayShowCursor(CGMainDisplayID())
    except Exception:
        pass


def enter_remote(y):
    """Bascule : on fige le curseur local et on envoie l'entrée au Mac pro."""
    global mode
    yf = max(0.0, min(1.0, y / H))
    CGAssociateMouseAndMouseCursorPosition(False)
    try:
        CGDisplayHideCursor(CGMainDisplayID())
    except Exception:
        pass
    CGWarpMouseCursorPosition((2.0, y))
    mode = "remote"
    sendq.put({"t": "enter", "yf": yf})


def exit_remote(yf):
    """Retour : on rend la main au Mac perso."""
    global mode
    y = yf * H
    CGAssociateMouseAndMouseCursorPosition(True)
    CGWarpMouseCursorPosition((6.0, y))
    try:
        CGDisplayShowCursor(CGMainDisplayID())
    except Exception:
        pass
    mode = "local"


def forward(type_, event, flags):
    if type_ in MOVE_TYPES:
        dx = CGEventGetIntegerValueField(event, kCGMouseEventDeltaX)
        dy = CGEventGetIntegerValueField(event, kCGMouseEventDeltaY)
        if dx or dy:
            sendq.put({"t": "m", "dx": int(dx), "dy": int(dy), "f": int(flags)})
    elif type_ in BTN_DOWN or type_ in BTN_UP:
        btn = CGEventGetIntegerValueField(event, kCGMouseEventButtonNumber)
        sendq.put({"t": "b", "btn": int(btn), "down": type_ in BTN_DOWN, "f": int(flags)})
    elif type_ == kCGEventScrollWheel:
        a1 = CGEventGetIntegerValueField(event, kCGScrollWheelEventDeltaAxis1)
        a2 = CGEventGetIntegerValueField(event, kCGScrollWheelEventDeltaAxis2)
        sendq.put({"t": "s", "a1": int(a1), "a2": int(a2)})
    elif type_ in (kCGEventKeyDown, kCGEventKeyUp):
        code = CGEventGetIntegerValueField(event, kCGKeyboardEventKeycode)
        sendq.put({"t": "k", "code": int(code), "down": type_ == kCGEventKeyDown, "f": int(flags)})
    elif type_ == kCGEventFlagsChanged:
        sendq.put({"t": "f", "f": int(flags)})


def tap_cb(proxy, type_, event, refcon):
    global mode

    if type_ in (kCGEventTapDisabledByTimeout, kCGEventTapDisabledByUserInput):
        CGEventTapEnable(tap, True)
        return event

    flags = CGEventGetFlags(event)

    # Déblocage d'urgence : Ctrl+Alt+Cmd+Échap
    if type_ == kCGEventKeyDown:
        code = CGEventGetIntegerValueField(event, kCGKeyboardEventKeycode)
        if code == KEY_ESCAPE and (flags & (FLAG_CTRL | FLAG_ALT | FLAG_CMD)) == (FLAG_CTRL | FLAG_ALT | FLAG_CMD):
            if mode == "remote":
                exit_remote(0.5)
            return None

    if mode == "local":
        if type_ in MOVE_TYPES:
            loc = CGEventGetLocation(event)
            dx = CGEventGetIntegerValueField(event, kCGMouseEventDeltaX)
            if loc.x <= 0 and dx < 0:
                enter_remote(loc.y)
                return None
        return event  # laisse passer vers le Mac perso
    else:
        forward(type_, event, flags)
        return None   # avale l'événement en local


def sender():
    while True:
        msg = sendq.get()
        try:
            conn.sendall((json.dumps(msg) + "\n").encode())
        except OSError:
            break


def receiver():
    buf = b""
    while True:
        try:
            data = conn.recv(4096)
        except OSError:
            break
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
            if msg.get("t") == "back":
                exit_remote(float(msg.get("yf", 0.5)))
    # connexion perdue : on ne reste jamais figé
    if mode == "remote":
        exit_remote(0.5)


def main():
    global conn, tap
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 7001

    atexit.register(cleanup)
    signal.signal(signal.SIGINT, lambda *a: (cleanup(), sys.exit(0)))

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(1)
    print(f"Écran perso : {int(W)}x{int(H)}")
    print(f"En attente du Mac pro sur le port {port}…")
    conn, addr = srv.accept()
    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    print("Mac pro connecté :", addr)

    threading.Thread(target=sender, daemon=True).start()
    threading.Thread(target=receiver, daemon=True).start()

    m = mask(kCGEventMouseMoved, kCGEventLeftMouseDown, kCGEventLeftMouseUp,
             kCGEventRightMouseDown, kCGEventRightMouseUp,
             kCGEventOtherMouseDown, kCGEventOtherMouseUp,
             kCGEventLeftMouseDragged, kCGEventRightMouseDragged,
             kCGEventOtherMouseDragged, kCGEventScrollWheel,
             kCGEventKeyDown, kCGEventKeyUp, kCGEventFlagsChanged)

    tap = CGEventTapCreate(kCGSessionEventTap, kCGHeadInsertEventTap,
                           kCGEventTapOptionDefault, m, tap_cb, None)
    if not tap:
        print("ERREUR : impossible de créer le tap.")
        print("Accorde Accessibilité ET Input Monitoring au Terminal (Réglages Système > Confidentialité et sécurité), puis relance.")
        sys.exit(1)

    src = CFMachPortCreateRunLoopSource(None, tap, 0)
    CFRunLoopAddSource(CFRunLoopGetCurrent(), src, kCFRunLoopCommonModes)
    CGEventTapEnable(tap, True)
    print("Prêt. Pousse le curseur contre le bord GAUCHE pour passer sur le Mac pro.")
    print("Déblocage d'urgence : Ctrl+Alt+Cmd+Échap.")
    CFRunLoopRun()


if __name__ == "__main__":
    main()
