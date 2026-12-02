# SPDX-License-Identifier: GPL-3.0-or-later
"""Long Windows I/O paths with unchanged logical names and ownership keys."""
import errno
import ntpath
import os
from pathlib import Path as NativePath, WindowsPath
import sys


def logical_windows(value):
    text=os.fspath(value).replace('/','\\')
    if text[:8].casefold()=='\\\\?\\unc\\':return '\\\\'+text[8:]
    if text.startswith('\\\\?\\'):
        text=text[4:]
        if not ntpath.splitdrive(text)[0].endswith(':'):raise ValueError('請使用磁碟路徑或 UNC 共用路徑')
    if text.startswith('\\\\.\\'):raise ValueError('不支援 Windows 裝置路徑')
    return text


def utf16_length(value):return len(str(value).encode('utf-16-le'))//2


def windows_io(value):
    text=logical_windows(value)
    drive,tail=ntpath.splitdrive(text)
    # Prefix even short absolute roots: os.walk/shutil append descendants as
    # strings, which may exceed MAX_PATH although the starting root is short.
    if not drive or not tail.startswith('\\'):return text
    text=ntpath.normpath(text)
    return '\\\\?\\UNC\\'+text[2:] if text.startswith('\\\\') else '\\\\?\\'+text


class WindowsPathIO:
    """Mixin also exercised with PureWindowsPath on non-Windows test hosts."""
    def __new__(cls,*parts):return super().__new__(cls,*(logical_windows(p) for p in parts))
    def __init__(self,*parts):
        if sys.version_info>=(3,12):super().__init__(*(logical_windows(p) for p in parts))
    def __fspath__(self):return windows_io(str(self))
    def resolve(self,strict=False):return type(self)(super().resolve(strict=strict))
    def absolute(self):return type(self)(super().absolute())
    def iterdir(self):
        for path in WindowsPath(windows_io(str(self))).iterdir():yield type(self)(path)
    def glob(self,pattern,**kwargs):
        for path in WindowsPath(windows_io(str(self))).glob(pattern,**kwargs):yield type(self)(path)
    def rglob(self,pattern,**kwargs):
        for path in WindowsPath(windows_io(str(self))).rglob(pattern,**kwargs):yield type(self)(path)


class LongWindowsPath(WindowsPathIO,WindowsPath):pass
Path=LongWindowsPath if os.name=='nt' else NativePath


def check_runtime_root(root,windows=None):
    """The native SDK/Blender receive normal paths, never the I/O-only prefix.
    Bound live scope/checkpoint paths conservatively; deep backup I/O can be long.
    """
    if windows is None:windows=os.name=='nt'
    if not windows:return
    root=logical_windows(root)
    drive,tail=ntpath.splitdrive(root)
    if not drive or not tail.startswith('\\'):raise ValueError('請指定完整磁碟或 UNC 共用路徑')
    for part in tail.split('\\'):
        if utf16_length(part)>255:raise ValueError('單一資料夾名稱超過 Windows 長度上限，請縮短該名稱')
    longest=ntpath.join(root,'scope-cache','scope-'+'0'*64+'.igz.pending')
    if utf16_length(longest)>=240:
        raise ValueError('共用位置層級太深：Blender／D5 的工作路徑需較短；請選擇較上層的共用資料夾。深層歷史備份另有長路徑支援。')


def file_error(error,phase):
    path=getattr(error,'filename',None) or getattr(error,'filename2',None) or ''
    if os.name=='nt' and path:
        try:path=logical_windows(path)
        except ValueError:pass
    count=utf16_length(path) if path else None
    code=getattr(error,'winerror',None)
    if code==206 or getattr(error,'errno',None)==errno.ENAMETOOLONG:
        reason='路徑或單一檔名超過系統／伺服器限制，請選較上層資料夾'
    elif code in (53,64,67,121,1231):reason='共用網路位置無法存取，請確認連線'
    elif getattr(error,'errno',None) in (errno.EACCES,errno.EPERM):reason='沒有足夠的讀寫權限'
    elif count and count>=248 and getattr(error,'errno',None)==errno.ENOENT:
        reason='長路徑無法開啟；請確認伺服器長路徑支援及網路連線，或改用較上層資料夾'
    else:reason='檔案無法讀寫，請確認資料仍存在、權限及網路連線'
    return phase+'未完成：'+reason+(f'\n路徑長度：{count} 字元\n{path}' if path else '')+'\n原本機配對仍保留；請勿手動只搬單一 BLEND。'
