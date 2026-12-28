"""Local workspace launcher (Tk GUI; no shell and no automatic filesystem scan)."""
import json
import logging
import os
import threading
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
import secrets
import socket
import webbrowser
from .dashboard import handler_factory
from .workspace import prepare
from .collection import checked_root


def default_directory():
    return Path(os.environ.get('LOCALAPPDATA',Path.home()/'.local'/'share'))/'NileFinReports'/'workspace'


def open_workspace(service):
    """Only launch the browser after the loopback server has started."""
    from http.client import HTTPConnection
    from urllib.parse import urlsplit
    address = service.start() + '/home'
    parsed=urlsplit(address)
    if parsed.scheme!='http' or parsed.hostname!='127.0.0.1' or parsed.username or parsed.password or parsed.path!='/home' or parsed.query or parsed.fragment or not parsed.port:
        raise ValueError('Unexpected local workspace address')
    # Explicit loopback socket; no environment proxies or redirect following.
    conn=HTTPConnection('127.0.0.1',parsed.port,timeout=10)
    try:
        conn.request('GET','/home')
        with conn.getresponse() as response:
            if response.status != 200:
                raise ValueError('Workspace did not become ready')
    finally: conn.close()
    return address, webbrowser.open(address)


@contextmanager
def workspace_lock(directory):
    """OS releases the advisory lock on process exit, including crashes."""
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    with (directory/'.launcher.lock').open('a+b') as f:
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError as exc:raise ValueError('This workspace is already open') from exc
        else:
            import fcntl
            try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError as exc:raise ValueError('This workspace is already open') from exc
        yield


class LocalServer(ThreadingHTTPServer):
    # Windows SO_REUSEADDR could bind another live service's port.
    allow_reuse_address=False
    def server_bind(self):
        if os.name=='nt' and hasattr(socket,'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()


class WorkspaceServer:
    def __init__(self,directory,root=None,port=8765):
        self.directory=Path(directory).resolve()
        self.root=checked_root(root) if root else None
        self.preferred=port
        self.server=None;self.thread=None;self._lock=None

    def start(self):
        if self.server is not None:return self.url
        lock=workspace_lock(self.directory);lock.__enter__();self._lock=lock
        try:
            paths=prepare(self.directory)
            # Port contention never attaches to a different local service.
            handler=handler_factory(paths['registry'],secrets.token_hex(32),0,paths['global'],paths['review'],self.root)
            try:self.server=LocalServer(('127.0.0.1',self.preferred),handler)
            except OSError:
                self.server=LocalServer(('127.0.0.1',0),handler)
            self.server.daemon_threads=False
            port=self.server.server_port
            self.server.RequestHandlerClass=handler_factory(paths['registry'],secrets.token_hex(32),port,paths['global'],paths['review'],self.root)
            self.thread=threading.Thread(target=self.server.serve_forever,name='nilefin-local-server',daemon=True)
            self.thread.start();self.url=f'http://127.0.0.1:{port}'
            return self.url
        except BaseException:
            if self.server:self.server.server_close();self.server=None
            lock.__exit__(None,None,None);self._lock=None
            raise

    def stop(self):
        if self.server is None:return
        try:
            self.server.shutdown();self.server.server_close();self.thread.join()
        finally:
            self.server=None;self.thread=None
            self._lock.__exit__(None,None,None);self._lock=None


def main(directory=None):
    import tkinter as tk
    from tkinter import filedialog,messagebox,ttk
    root=tk.Tk();root.title('NileFinReports');root.geometry('650x430')
    workspace=Path(directory or default_directory()).expanduser().resolve()
    config=workspace/'launcher.json'
    initial=''
    try:
        data=json.loads(config.read_text(encoding='utf-8'))
        if data.get('report_folder'):initial=str(checked_root(data['report_folder']))
    except (ValueError,OSError,TypeError):pass
    folder=tk.StringVar(value=initial);status=tk.StringVar(value='Starting / جارٍ التشغيل')
    service=None
    box=ttk.Frame(root,padding=22);box.pack(fill='both',expand=True)
    ttk.Label(box,text='NileFinReports',font=('Segoe UI',20,'bold')).pack(anchor='w')
    ttk.Label(box,text='Local research workspace · مساحة البحث المحلية').pack(anchor='w',pady=5)
    workspace_label=tk.StringVar(value=f'Data / البيانات: {workspace}')
    ttk.Label(box,textvariable=workspace_label,wraplength=560).pack(anchor='w')
    ttk.Label(box,text='Report folder / مجلد التقارير (optional)').pack(anchor='w',pady=(18,4))
    line=ttk.Frame(box);line.pack(fill='x');entry=ttk.Entry(line,textvariable=folder,state='readonly');entry.pack(side='left',fill='x',expand=True)
    def choose():
        selected=filedialog.askdirectory(title='Select report folder / اختر مجلد التقارير')
        if selected:folder.set(selected)
    select_button=ttk.Button(line,text='Choose… / اختر',command=choose);select_button.pack(side='left',padx=5)
    clear_button=ttk.Button(line,text='Clear / مسح',command=lambda:folder.set(''));clear_button.pack(side='left')
    ttk.Label(box,textvariable=status,wraplength=560).pack(anchor='w',pady=15)
    buttons=ttk.Frame(box);buttons.pack(anchor='w')
    def start():
        nonlocal service
        try:
            if not service:
                service=WorkspaceServer(workspace,folder.get() or None)
                status.set('Preparing local workspace / تجهيز مساحة العمل')
                root.update_idletasks()
                service.start()
                # No passwords or secrets in launcher settings. The folder is explicitly selected.
                temp=config.with_suffix('.tmp')
                temp.write_text(json.dumps({'report_folder':folder.get()},ensure_ascii=False),encoding='utf-8')
                temp.replace(config)
                select_button.configure(state='disabled');clear_button.configure(state='disabled')
            address, opened = open_workspace(service)
            status.set('Running / يعمل: '+address)
            if not opened:
                messagebox.showinfo('NileFinReports',
                    'Open this address in your browser / افتح هذا الرابط في المتصفح:\n'+address)
        except Exception as exc:
            if service:service.stop();service=None
            status.set('Could not start / تعذر التشغيل')
            select_button.configure(state='normal');clear_button.configure(state='normal')
            try:
                workspace.mkdir(parents=True,exist_ok=True)
                handler=logging.FileHandler(workspace/'launcher-error.log',encoding='utf-8')
                logger=logging.getLogger('nilefin-launcher');logger.addHandler(handler)
                try:logger.exception('Launcher startup failed')
                finally:logger.removeHandler(handler);handler.close()
            except OSError:pass
            messagebox.showerror('NileFinReports',str(exc)+'\nTechnical log / سجل الدعم: '+str(workspace/'launcher-error.log'))
    def stop():
        nonlocal service
        if service:
            status.set('Stopping active requests / إيقاف العمليات');root.update_idletasks()
            service.stop();service=None
        select_button.configure(state='normal');clear_button.configure(state='normal')
        status.set('Stopped / متوقف')
    ttk.Button(buttons,text='Open / تشغيل',command=start).pack(side='left',padx=4)
    ttk.Button(buttons,text='Stop / إيقاف',command=stop).pack(side='left',padx=4)
    def close():
        stop();root.destroy()
    ttk.Button(buttons,text='Exit / خروج',command=close).pack(side='left',padx=4)
    maintenance=ttk.Frame(box);maintenance.pack(anchor='w',pady=(10,0))
    def backup_copy():
        from .workspace_backup import backup
        destination=filedialog.asksaveasfilename(title='New backup directory / مجلد نسخ احتياطي جديد')
        if not destination:return
        if service and not messagebox.askyesno('NileFinReports','Stop workspace for verified backup? / إيقاف مساحة العمل لإنشاء نسخة احتياطية؟'):return
        try:
            stop()
            result=backup(workspace,destination)
            messagebox.showinfo('NileFinReports','Verified backup / نسخة احتياطية متحقق منها:\n'+result['destination']+'\nExternal report folders are not copied / مجلدات التقارير الخارجية لا تُنسخ')
        except (ValueError,OSError) as exc:messagebox.showerror('NileFinReports',str(exc))
    def restore_copy():
        nonlocal workspace, config
        from .workspace_backup import restore
        selected=filedialog.askdirectory(title='Select backup directory / اختر مجلد النسخة الاحتياطية')
        if not selected:return
        destination=filedialog.asksaveasfilename(title='New restored workspace directory / مجلد استعادة جديد')
        if not destination:return
        try:
            result=restore(selected,destination)
            if messagebox.askyesno('NileFinReports','Restored to new directory (original unchanged). Open it now? / تمت الاستعادة في مجلد جديد دون تغيير الأصل. هل تريد فتحه الآن؟\n'+result['destination']):
                stop();workspace=Path(result['destination']);config=workspace/'launcher.json'
                folder.set('');workspace_label.set(f'Data / البيانات: {workspace}');start()
        except (ValueError,OSError) as exc:messagebox.showerror('NileFinReports',str(exc))
    ttk.Button(maintenance,text='Backup / نسخ احتياطي',command=backup_copy).pack(side='left',padx=4)
    ttk.Button(maintenance,text='Restore copy / استعادة نسخة',command=restore_copy).pack(side='left',padx=4)
    ttk.Label(box,text='Keep this window open while using the browser.\nاترك هذه النافذة مفتوحة أثناء استخدام المتصفح.',wraplength=560).pack(anchor='w',pady=15)
    root.protocol('WM_DELETE_WINDOW',close)
    root.after(150,start)
    root.mainloop()


if __name__=='__main__':
    import sys
    main(sys.argv[1] if len(sys.argv)>1 and sys.argv[1] else None)
