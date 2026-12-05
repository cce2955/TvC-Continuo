"""Shared export path for the Balance workspace and Frame Data editor."""
import json
import os
import tempfile
from .edit_history import SESSION_HISTORIES
from .portable_patch import build_entries


def session_document(histories=None):
    if histories is None:histories=SESSION_HISTORIES
    edits=[e for h in tuple(histories.values()) for e in tuple(h.entries)]
    chars,skipped=build_entries(edits)
    if not chars:raise ValueError(f'No portable move edits recorded ({skipped} unsupported edits).')
    return {'schema':'tvc_continuo.frame_data_patch.v1','title':'Continuo balance patch','characters':chars},skipped


def write_document(path, document):
    """Write atomically in the destination directory; don't damage old exports."""
    path=os.path.abspath(path)
    fd,tmp=tempfile.mkstemp(prefix='.continuo-',suffix='.tmp',dir=os.path.dirname(path))
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(document,f,indent=2);f.write('\n')
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def export_dialog(parent):
    from tkinter import filedialog,messagebox
    try:
        doc,skipped=session_document()
        path=filedialog.asksaveasfilename(parent=parent,title='Export balance patch',initialfile='Continuo_balance.json',defaultextension='.json',filetypes=[('Balance patch','*.json')])
        if not path:return None
        write_document(path,doc)
        count=sum(len(c['changes']) for c in doc['characters'].values())
        messagebox.showinfo('Balance patch',f'Exported {count} verified move(s). {skipped} unsupported edit(s) excluded.\n\nShare the JSON with another updated Continuo user. Put it in fd_patches and load the matching character.',parent=parent)
        return count,skipped
    except Exception as exc:
        messagebox.showerror('Export balance patch',str(exc),parent=parent)
        return None


def open_export_dialog():
    from tvcgui.core.tk_host import tk_call
    tk_call(export_dialog)
