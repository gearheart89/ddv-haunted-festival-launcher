"""Automatic, single-file Windows launcher for the tested festival patch."""
from __future__ import annotations

from datetime import datetime
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
from queue import Empty, Queue
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk

from core import (EXPECTED_BUILD, VERSION, Refused, check_date, find_installation,
                  game_process, launch_game, load_manifest, process_path,
                  script_source, steam_executable, validate_installation)


def configure_log():
    folder = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'DDVFestivalLauncher'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'launcher.log'
    handler = RotatingFileHandler(path, maxBytes=512_000, backupCount=1, encoding='utf-8')
    logging.basicConfig(level=logging.INFO, handlers=[handler], format='%(asctime)s %(message)s')
    logging.info('Launcher %s started', VERSION)
    return path


class Worker:
    def __init__(self, events):
        self.events = events
        self.stop = threading.Event()
        self.choice = Queue()
        self.restart = threading.Event()

    def emit(self, event, **detail):
        logging.info('%s %s', event, json.dumps(detail, ensure_ascii=False))
        self.events.put({'event': event, **detail})

    def run(self):
        try:
            while not self.stop.is_set():
                self.cycle()
                if self.stop.is_set():
                    return
                self.restart.clear()
                self.emit('closed')
                while not self.stop.wait(.2):
                    if self.restart.is_set():
                        break
        except Exception as exc:
            logging.exception('Launcher stopped')
            self.emit('failed', detail=str(exc))

    def cycle(self):
        check_date()
        import frida
        device = frida.get_local_device()
        manifest = load_manifest()
        process = game_process(device)
        steam = steam_executable()
        root = process_path(process.pid).parent if process else find_installation(steam)
        if root is None:
            self.emit('choose', detail='Select ddv.exe in your Disney Dreamlight Valley installation.')
            while not self.stop.is_set():
                try:
                    selected = self.choice.get(timeout=.2)
                    break
                except Empty:
                    pass
            else:
                return
            if not selected:
                self.stop.set()
                self.emit('cancelled')
                return
            root = Path(selected).parent
        self.emit('status', detail='Checking your installed DDV version', note='Making sure your installed DDV matches the exact version this temporary patch was built for. No game memory has been changed.')
        last_progress = [0.0]
        last_liveness = [0.0]
        exited = [False]

        def interrupted():
            if self.stop.is_set():
                return True
            if process and time.monotonic() - last_liveness[0] > 1:
                current = game_process(device)
                last_liveness[0] = time.monotonic()
                exited[0] = current is None or current.pid != process.pid
            return exited[0]

        def progress(text):
            if time.monotonic() - last_progress[0] > .35:
                last_progress[0] = time.monotonic()
                self.events.put({'event': 'status', 'detail': 'Checking your installed DDV version',
                                 'note': 'Making sure your installed DDV matches the exact version this temporary patch was built for.\n\n' + text})

        checked = validate_installation(root, manifest, progress, interrupted)
        if checked is None:
            return
        root = checked
        if process is None:
            self.emit('status', detail='Starting Dreamlight Valley', note='Temporary patching is automatic. The patch applies only to this game session. Close DDV to remove it; no unpatch step is needed.')
            launch_game(steam, root)
            self.emit('launched')
            started = time.monotonic()
            while not self.stop.wait(.75):
                process = game_process(device)
                if process:
                    break
                if time.monotonic() - started > 300:
                    raise Refused('Steam did not start DDV within five minutes. Start DDV normally and reopen this launcher. No changes were made.')
            if self.stop.is_set():
                return
            actual = process_path(process.pid).parent.resolve()
            # Always verify the process Steam actually launched, not just the discovered folder.
            # Steam can update the SAME installation after the pre-launch check.
            self.emit('status', detail='Rechecking DDV after Steam startup', note='Making sure Steam launched the exact supported version before applying the temporary patch.')
            root = validate_installation(actual, manifest, progress, interrupted)
            if root is None:
                return
        if process_path(process.pid).resolve() != (root / 'ddv.exe').resolve():
            raise Refused('The running executable does not match the checked installation. No changes were made.')
        check_date()
        self.emit('status', detail='Waiting for game initialization', note='Temporary patching is automatic. The patch applies only to this game session. Close DDV to remove it; no unpatch step is needed.')
        session = None
        script = None
        detached = threading.Event()
        messages = Queue()
        try:
            try:
                session = device.attach(process.pid)
            except frida.ProcessNotFoundError:
                return
            session.on('detached', lambda *_: detached.set())
            script = session.create_script(script_source(root / 'GameAssembly.dll'))

            def message(payload, _):
                if payload['type'] == 'send':
                    messages.put(payload['payload'])
                else:
                    messages.put({'event': 'failed', 'detail': payload.get('description', 'Unexpected patch error')})

            script.on('message', message)
            script.load()
            applied = False
            while not self.stop.is_set():
                try:
                    item = messages.get(timeout=.25)
                except Empty:
                    if detached.is_set():
                        # A lost attachment is not proof that the process exited.
                        still_running = game_process(device)
                        if still_running and still_running.pid == process.pid:
                            raise RuntimeError('The connection to DDV was lost while the game is still running. '
                                               'Any applied memory override remains until the game exits. Restart the launcher to reconnect.')
                        return
                    continue
                event = item['event']
                if event == 'failed':
                    raise RuntimeError(item['detail'])
                if event == 'armed':
                    module = Path(item['modulePath']).resolve()
                    if module != (root / 'GameAssembly.dll').resolve():
                        raise RuntimeError('The loaded game engine does not match the verified installation.')
                    logging.info('Patch armed for PID %s', process.pid)
                elif event == 'waiting':
                    self.events.put({'event': 'status', 'detail': item['detail'], 'note': 'Detection and temporary patching are automatic. The patch applies only to this game session. Close DDV to remove it; no unpatch step is needed.'})
                elif event == 'applied':
                    if Path(item['modulePath']).resolve() != (root / 'GameAssembly.dll').resolve():
                        raise RuntimeError('Unexpected game engine path.')
                    applied = True
                    self.emit('applied', **{k: v for k, v in item.items() if k != 'event'})
                elif event == 'expired':
                    self.emit('expired', detail=item['detail'])
                elif event.startswith('well_'):
                    logging.log(logging.WARNING if event == 'well_warning' else logging.INFO,
                                '%s %s', event, json.dumps(item, ensure_ascii=False))
            if not applied:
                logging.info('Stopped before patch confirmation')
        finally:
            if script and not detached.is_set():
                try:
                    script.exports_sync.stop()
                except Exception:
                    logging.info('Patch cleanup connection unavailable')
            if session:
                try:
                    session.detach()
                except Exception:
                    pass


class Launcher:
    def __init__(self, root, log_path):
        self.root = root
        self.events = Queue()
        self.worker = Worker(self.events)
        self.applied = False
        self.started = False
        self.closed_deadline = None
        self.close_timer = None
        self.minimize_timer = None
        root.title('Haunted Festival Launcher')
        root.geometry('640x560')
        root.minsize(640, 560)
        root.configure(bg='#142131')
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TFrame', background='#142131')
        style.configure('TLabel', background='#142131', foreground='#e9eef5', font=('Segoe UI', 11))
        style.configure('Title.TLabel', font=('Segoe UI Semibold', 21))
        style.configure('Status.TLabel', font=('Segoe UI Semibold', 15), foreground='#91dcca')
        style.configure('Muted.TLabel', foreground='#b4c4d6', font=('Segoe UI', 10))
        style.configure('TButton', font=('Segoe UI', 11), padding=(12, 8))
        style.configure('Patch.TButton', background='#91dcca', foreground='#142131', font=('Segoe UI Semibold', 11), padding=(16, 8))
        style.configure('TCheckbutton', background='#142131', foreground='#e9eef5', font=('Segoe UI', 11))
        style.map('TCheckbutton', background=[('active', '#142131')], foreground=[('active', '#e9eef5')])
        self.welcome = ttk.Frame(root, padding=26)
        self.welcome.pack(fill='both', expand=True)
        ttk.Label(self.welcome, text='Haunted Floating Festival', style='Title.TLabel').pack(anchor='w')
        ttk.Label(self.welcome, text='Temporary access for the current game session', style='Muted.TLabel').pack(anchor='w', pady=(4, 20))
        welcome_text = ('This patch temporarily enables the Haunted Floating Festival.\n\n'
                        'It applies only to the current DDV session. Close DDV to remove it; no unpatch process is needed.\n\n'
                        'Choose Next to review the item-spawning limitation before deciding whether to apply the temporary patch.')
        self.welcome_message = tk.StringVar(value=welcome_text)
        ttk.Label(self.welcome, textvariable=self.welcome_message, wraplength=570, justify='left').pack(anchor='w')
        self.spawn_acknowledged = tk.BooleanVar(value=False)
        self.ack_page = None
        self.patch_button = None
        welcome_buttons = ttk.Frame(self.welcome)
        welcome_buttons.pack(side='bottom', fill='x')
        self.welcome_patch_button = ttk.Button(welcome_buttons, text='Next', style='Patch.TButton', command=self.show_acknowledgement)
        self.welcome_patch_button.pack(side='left')
        ttk.Button(welcome_buttons, text='Close', command=self.close).pack(side='right')
        ttk.Label(self.welcome, text='No game or save files are edited. Normal quest progress can still be saved.\nSupported Steam build only • Usable through December 10, 2026.',
                  style='Muted.TLabel', wraplength=570).pack(side='bottom', anchor='w', pady=(12, 18))
        try:
            check_date()
        except Refused as exc:
            self.welcome_message.set(str(exc))
            self.welcome_patch_button.state(['disabled'])
        root.protocol('WM_DELETE_WINDOW', self.close)

    def show_acknowledgement(self):
        if self.started or self.ack_page is not None:
            return
        try:
            check_date()
        except Refused as exc:
            self.welcome_message.set(str(exc))
            self.welcome_patch_button.state(['disabled'])
            return
        self.welcome.pack_forget()
        self.spawn_acknowledged.set(False)
        self.ack_page = ttk.Frame(self.root, padding=26)
        self.ack_page.pack(fill='both', expand=True)
        ttk.Label(self.ack_page, text='Island access only', style='Title.TLabel').pack(anchor='w')
        ttk.Label(self.ack_page, text='Please acknowledge before continuing',
                  style='Muted.TLabel').pack(anchor='w', pady=(4, 20))
        self.ack_message = tk.StringVar(value=(
            'This patch lets you visit the Haunted Floating Festival.\n\n'
            'It does not re-enable spawning for:\n\n'
            '• Blue skeleton fish\n'
            '• White roses\n'
            '• Raven/crow feathers\n\n'
            'It does not restore all festival activities or puzzles.'))
        ttk.Label(self.ack_page, textvariable=self.ack_message, wraplength=570,
                  justify='left').pack(anchor='w')
        ttk.Checkbutton(self.ack_page, text='I understand that these item spawns are not restored.',
                        variable=self.spawn_acknowledged,
                        command=self.update_patch_button).pack(anchor='w', pady=(20, 16))
        buttons = ttk.Frame(self.ack_page)
        buttons.pack(side='bottom', fill='x')
        ttk.Button(buttons, text='Back', command=self.back_to_welcome).pack(side='left')
        self.patch_button = ttk.Button(buttons, text='Patch', style='Patch.TButton', command=self.start_patch)
        self.patch_button.state(['disabled'])
        self.patch_button.pack(side='left', padx=(12, 0))
        ttk.Button(buttons, text='Close', command=self.close).pack(side='right')

    def back_to_welcome(self):
        if self.started or self.ack_page is None:
            return
        self.ack_page.destroy()
        self.ack_page = None
        self.patch_button = None
        self.spawn_acknowledged.set(False)
        self.welcome.pack(fill='both', expand=True)

    def update_patch_button(self):
        if self.ack_page is None:
            return
        try:
            check_date()
        except Refused as exc:
            self.ack_message.set(str(exc))
            self.patch_button.state(['disabled'])
            return
        self.patch_button.state(['!disabled'] if self.spawn_acknowledged.get() else ['disabled'])

    def start_patch(self):
        if self.started or self.ack_page is None or not self.spawn_acknowledged.get():
            return
        try:
            check_date()
        except Refused as exc:
            self.ack_message.set(str(exc))
            self.patch_button.state(['disabled'])
            return
        self.started = True
        self.ack_page.destroy()
        self.ack_page = None
        self.welcome.destroy()
        root = self.root
        frame = ttk.Frame(root, padding=26)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text='Haunted Floating Festival', style='Title.TLabel').pack(anchor='w')
        ttk.Label(frame, text='Automatic access for the tested Steam build', style='Muted.TLabel').pack(anchor='w', pady=(4, 24))
        self.status = tk.StringVar(value='Checking your installed DDV version…')
        self.note = tk.StringVar(value='Making sure your installed DDV matches the exact version this temporary patch was built for. Please leave this launcher running.')
        ttk.Label(frame, textvariable=self.status, style='Status.TLabel', wraplength=570).pack(anchor='w')
        ttk.Label(frame, textvariable=self.note, wraplength=570, justify='left').pack(anchor='w', pady=(12, 16))
        self.bar = ttk.Progressbar(frame, mode='indeterminate')
        self.bar.pack(fill='x', pady=(0, 16))
        self.bar.start(20)
        self.buttons = ttk.Frame(frame)
        self.buttons.pack(fill='x', side='bottom')
        self.restart_button = ttk.Button(self.buttons, text='Restart DDV', command=self.restart)
        self.close_button = ttk.Button(self.buttons, text='Close launcher', command=self.close)
        self.close_button.pack(side='right')
        ttk.Label(frame, text='Memory only • No game or save files edited\nUsable through December 10, 2026 • Quest progress can still be saved.',
                  style='Muted.TLabel', wraplength=570).pack(anchor='w', side='bottom', pady=(12, 18))
        root.protocol('WM_DELETE_WINDOW', self.close)
        threading.Thread(target=self.worker.run, daemon=True, name='festival-launcher').start()
        root.after(100, self.poll)

    def cancel_minimize(self):
        if self.minimize_timer:
            self.root.after_cancel(self.minimize_timer)
            self.minimize_timer = None

    def poll(self):
        try:
            while True:
                item = self.events.get_nowait()
                event = item['event']
                if event == 'status':
                    self.status.set(item['detail'])
                    self.note.set(item.get('note', ''))
                elif event == 'choose':
                    self.root.deiconify()
                    choice = filedialog.askopenfilename(parent=self.root, title='Locate Disney Dreamlight Valley — select ddv.exe', filetypes=[('Dreamlight Valley', 'ddv.exe')])
                    self.worker.choice.put(choice)
                elif event == 'applied':
                    self.applied = True
                    self.bar.stop()
                    self.status.set('Festival access enabled')
                    self.note.set('Load your save normally, then use the festival portal in the Plaza.\n\n'
                                  'The launcher will minimize automatically. This temporary patch applies only to this game session. Close DDV to remove it; no unpatch step is needed.')
                    self.cancel_minimize()
                    self.minimize_timer = self.root.after(4000, self.root.iconify)
                elif event == 'closed':
                    self.cancel_minimize()
                    self.bar.stop()
                    self.root.deiconify()
                    self.closed_deadline = time.monotonic() + 15
                    self.note.set('Dreamlight Valley has closed. You can restart it with the patch, or close this launcher now.')
                    self.close_button.configure(text='Close now')
                    self.restart_button.pack(side='left')
                    self.countdown()
                elif event == 'expired':
                    self.cancel_minimize()
                    self.bar.stop()
                    self.status.set('Festival availability has ended')
                    self.note.set('The December 10 cutoff has been reached. Close DDV to clear the temporary patch; no unpatch step is needed.')
                elif event == 'failed':
                    self.cancel_minimize()
                    self.bar.stop()
                    self.root.deiconify()
                    self.root.geometry('720x560')
                    self.status.set('Launcher stopped')
                    self.note.set(item['detail'])
                    self.close_button.configure(text='Close now')
                elif event == 'cancelled':
                    self.close()
                    return
        except Empty:
            pass
        self.root.after(100, self.poll)

    def countdown(self):
        if self.closed_deadline is None:
            return
        seconds = max(0, int(self.closed_deadline - time.monotonic() + .999))
        self.status.set(f'DDV closed — closing in {seconds} seconds')
        if seconds == 0:
            self.close()
        else:
            self.close_timer = self.root.after(200, self.countdown)

    def restart(self):
        if self.close_timer:
            self.root.after_cancel(self.close_timer)
            self.close_timer = None
        self.closed_deadline = None
        self.applied = False
        self.restart_button.pack_forget()
        self.close_button.configure(text='Close launcher')
        self.status.set('Rechecking your installed DDV version…')
        self.note.set('The game will start automatically after the checks pass.')
        self.bar.start(20)
        self.worker.restart.set()

    def close(self):
        self.worker.stop.set()
        self.root.destroy()


def verification_cli(argv=None):
    """Read-only release test path; never creates a Worker or discovers DDV."""
    import argparse
    parser = argparse.ArgumentParser(description='Haunted Festival Launcher')
    parser.add_argument('--verify-installation', type=Path)
    parser.add_argument('--verification-report', type=Path)
    args = parser.parse_args(argv)
    if args.verify_installation is None and args.verification_report is None:
        return None
    if args.verify_installation is None or args.verification_report is None:
        parser.error('Both --verify-installation and --verification-report are required.')
    report = args.verification_report.resolve()
    if report.is_relative_to(args.verify_installation.resolve()):
        parser.error('The verification report must be outside the installation being checked.')
    if report.exists():
        parser.error('The verification report already exists; choose a new report path.')
    progress = []
    try:
        validate_installation(args.verify_installation, progress=progress.append)
        result = {'status': 'accepted'}
        code = 0
    except Refused as exc:
        result = {'status': 'refused', 'reason': str(exc)}
        code = 3
    except Exception as exc:
        result = {'status': 'error', 'reason': str(exc)}
        code = 2
    result.update({'mode': 'read-only installation verification',
                   'checksumVerificationStarted': bool(progress), 'checks': progress})
    report.parent.mkdir(parents=True, exist_ok=True)
    with report.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2)
    return code


def main():
    verification = verification_cli()
    if verification is not None:
        return verification
    import ctypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None, False, 'Local\\DDVHauntedFestivalLauncher-1')
    if not mutex:
        raise OSError('Cannot initialize launcher instance guard')
    if ctypes.get_last_error() == 183:
        ctypes.windll.user32.MessageBoxW(None, 'The Festival Launcher is already running. Look for it on your taskbar.', 'Festival Launcher', 0x40)
        return
    try:
        log_path = configure_log()
        root = tk.Tk()
        Launcher(root, log_path)
        root.mainloop()
    finally:
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel.CloseHandle(mutex)


if __name__ == '__main__':
    raise SystemExit(main() or 0)
