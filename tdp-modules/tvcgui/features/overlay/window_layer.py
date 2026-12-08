"""Show the master overlay only while its Dolphin window is foreground."""
def sync_position(gui, con, dolphin, overlay, rect):
    if not overlay or not gui.IsWindow(overlay):
        return None
    valid = bool(dolphin and gui.IsWindow(dolphin) and not gui.IsIconic(dolphin) and rect and rect[2] > 0 and rect[3] > 0)
    focused = valid and gui.GetForegroundWindow() == dolphin
    topmost = bool(gui.GetWindowLong(overlay, con.GWL_EXSTYLE) & con.WS_EX_TOPMOST)
    visible = bool(gui.IsWindowVisible(overlay))
    flags = con.SWP_NOACTIVATE | con.SWP_NOOWNERZORDER
    if not focused:
        # Demotion alone can still leave the overlay above other windows.
        if visible or topmost:
            gui.SetWindowPos(overlay, con.HWND_NOTOPMOST, 0, 0, 0, 0,
                             flags | con.SWP_NOMOVE | con.SWP_NOSIZE | con.SWP_HIDEWINDOW)
        # Keep the normal renderer update loop running while hidden.
        return (rect[2], rect[3]) if valid else None
    x, y, w, h = rect
    if not visible:
        flags |= con.SWP_SHOWWINDOW
    gui.SetWindowPos(overlay, con.HWND_TOPMOST, x, y, w, h, flags)
    return w, h
