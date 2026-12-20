"""Processos próprios em Windows Job Objects; nunca encerra por nome ou PID avulso."""
from __future__ import annotations

import ctypes
from ctypes import wintypes as w
import os
from pathlib import Path
import subprocess
import threading
import time

_CRIACAO = threading.Lock()


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in
                ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                 "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class BASIC_LIMIT(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong), ("LimitFlags", w.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", w.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", w.DWORD),
                ("SchedulingClass", w.DWORD)]


class EXTENDED_LIMIT(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", BASIC_LIMIT), ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class ACCOUNTING(ctypes.Structure):
    _fields_ = [(n, ctypes.c_longlong) for n in
                ("TotalUserTime", "TotalKernelTime", "ThisPeriodTotalUserTime", "ThisPeriodTotalKernelTime")]
    _fields_ += [(n, w.DWORD) for n in
                 ("TotalPageFaultCount", "TotalProcesses", "ActiveProcesses", "TotalTerminatedProcesses")]


def kernel():
    if os.name != "nt":
        raise RuntimeError("Este executor exige Windows Job Objects; sem fallback inseguro")
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    definitions = {
        "CreateJobObjectW": ([ctypes.c_void_p, w.LPCWSTR], w.HANDLE),
        "SetInformationJobObject": ([w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD], w.BOOL),
        "AssignProcessToJobObject": ([w.HANDLE, w.HANDLE], w.BOOL),
        "QueryInformationJobObject": ([w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p], w.BOOL),
        "TerminateJobObject": ([w.HANDLE, w.UINT], w.BOOL),
        "ResumeThread": ([w.HANDLE], w.DWORD),
        "CloseHandle": ([w.HANDLE], w.BOOL),
    }
    for name, (args, result) in definitions.items():
        fn = getattr(k, name)
        fn.argtypes, fn.restype = args, result
    return k


def check(ok):
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())


class ProcessoProprio:
    """Cria suspenso, associa ao job exclusivo e só então permite execução.

    O handle do job não é herdado. Se o supervisor morrer, KILL_ON_JOB_CLOSE
    encerra também os descendentes. Não permite breakaway do job.
    """
    def __init__(self, argv, cwd, entrada, saida, erros):
        import _winapi
        import msvcrt
        self.api = _winapi
        self.k = kernel()
        self.job = self.k.CreateJobObjectW(None, None)
        check(self.job)
        self.process = None
        self.pid = None
        self.imagem = str(Path(argv[0]).resolve())
        self.suspenso = True
        thread = None
        arquivos = []
        try:
            limits = EXTENDED_LIMIT()
            limits.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
            check(self.k.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)))
            for path, mode in ((entrada, "rb"), (saida, "wb"), (erros, "wb")):
                arquivos.append(open(path, mode))
            handles = [msvcrt.get_osfhandle(f.fileno()) for f in arquivos]
            startup = subprocess.STARTUPINFO()
            startup.dwFlags = subprocess.STARTF_USESTDHANDLES
            startup.hStdInput, startup.hStdOutput, startup.hStdError = handles
            startup.lpAttributeList = {"handle_list": handles}
            # Lista explícita de handles evita herdar jobs/arquivos de outros workers.
            with _CRIACAO:
                try:
                    for h in handles:
                        os.set_handle_inheritable(h, True)
                    self.process, thread, self.pid, _ = _winapi.CreateProcess(
                        self.imagem, subprocess.list2cmdline(argv), None, None, True,
                        0x4 | 0x08000000 | 0x00080000,  # SUSPENDED | NO_WINDOW | EXTENDED_STARTUPINFO
                        None, str(cwd), startup)
                finally:
                    for h in handles:
                        os.set_handle_inheritable(h, False)
            check(self.k.AssignProcessToJobObject(self.job, self.process))
            self.thread = thread
            thread = None
        except BaseException:
            if self.process is not None:
                # Handle retornado pela criação, nunca PID obtido de registro em disco.
                _winapi.TerminateProcess(self.process, 125)
                _winapi.WaitForSingleObject(self.process, 5000)
                _winapi.CloseHandle(self.process)
                self.process = None
            if self.job:
                self.k.CloseHandle(self.job)
                self.job = None
            raise
        finally:
            if thread is not None:
                _winapi.CloseHandle(thread)
            for f in arquivos:
                f.close()

    def iniciar(self):
        if self.k.ResumeThread(self.thread) == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        self.api.CloseHandle(self.thread)
        self.thread = None
        self.suspenso = False

    def codigo(self):
        if self.api.WaitForSingleObject(self.process, 0) == 258:
            return None
        return self.api.GetExitCodeProcess(self.process)

    def ativos(self):
        info = ACCOUNTING()
        check(self.k.QueryInformationJobObject(self.job, 1, ctypes.byref(info), ctypes.sizeof(info), None))
        return info.ActiveProcesses

    def encerrar(self, prazo=5):
        check(self.k.TerminateJobObject(self.job, 1223))
        fim = time.monotonic() + prazo
        while self.ativos() and time.monotonic() < fim:
            time.sleep(0.02)
        if self.ativos():
            raise RuntimeError("Encerramento não confirmado; proibida transferência")
        if self.api.WaitForSingleObject(self.process, 5000) != 0:
            raise RuntimeError("Processo principal ainda não terminou")

    def fechar(self):
        try:
            if self.job:
                self.encerrar()
        finally:
            if getattr(self, "thread", None) is not None:
                self.api.CloseHandle(self.thread)
                self.thread = None
            if self.process is not None:
                self.api.CloseHandle(self.process)
                self.process = None
            if self.job:
                self.k.CloseHandle(self.job)
                self.job = None
