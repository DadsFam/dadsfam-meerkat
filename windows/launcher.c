/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
 *
 * Parts (add_arg, wfmt, the window's colours and the shortcut code) come from DadsFam Browser's Windows C files, also
 * under the MPL 2.0.
 *
 * DadsFam Meerkat.exe, the Windows starter:
 *
 *   "DadsFam Meerkat.exe" [address...]   start the browser (everything given goes to the engine)
 *   "DadsFam Meerkat.exe" --prepare      only make sure an engine is ready, with the window (the installer's last step)
 *   "DadsFam Meerkat.exe" --shortcuts [--desktop]   Start menu (and desktop) shortcuts, for the installer
 *   "DadsFam Meerkat.exe" --make-default             Windows Settings at the place where the main browser is picked
 *   "DadsFam Meerkat.exe" --clear-jumplist           take away the engine's own jump list (the update watcher, when the
 *                                                    last window has closed)
 *   "DadsFam Meerkat.exe" --bring-over               bring things over from DadsFam Browser (what was chosen comes on
 *                                                    standard input, from bringover.py), then start the browser again
 *   "DadsFam Meerkat.exe" --classic-top              the browser, once with the engine's own top bar
 *   "DadsFam Meerkat.exe" --version
 *
 * The engine is ungoogled-chromium, downloaded and checked for each person by the updater (the embedded Python in
 * python\, running app\run.py), in %LOCALAPPDATA%\DadsFam Meerkat\engines. current.txt names the one in use. When it is
 * missing or carries an older layer than this version, the "Getting DadsFam Meerkat ready" window runs
 * "run.py first-run --pipe" and shows its progress lines. No engine that wasn't checked is ever started. If DadsFam's
 * layer couldn't be put on again after an update, the checked engine in use starts with the layer it has (as on Linux),
 * so the browser opens and its update watcher can bring a fix. */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#include <windows.h>
#include <bcrypt.h>
#include <commctrl.h>
#include <objbase.h>
#include <propsys.h>
#include <sddl.h>
#include <shellapi.h>
#include <shlobj.h>
#include <shobjidl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#define APP_NAME L"DadsFam Meerkat"
#ifndef MK_TEXT
#define MK_TEXT L"0.0.0"
#endif

static struct { wchar_t *exe, *app, *data, *engines, *profile, *python, *pythonw, *runpy, *log; } at;

/* ------------------------------------------------------------------------------------------------ small things */

static void *xmalloc(size_t n) {
  void *p = malloc(n ? n : 1);
  if (!p) ExitProcess(3);
  return p;
}

static wchar_t *wfmt(const wchar_t *fmt, ...) {
  size_t room = 512;
  for (;;) {
    wchar_t *s = xmalloc(room * sizeof *s);
    va_list ap;
    int n;
    va_start(ap, fmt);
    n = _vsnwprintf(s, room - 1, fmt, ap);
    va_end(ap);
    if (n >= 0 && (size_t)n < room - 1) { s[n] = 0; return s; }
    free(s);
    if (room > (1u << 20)) return NULL;
    room *= 2;
  }
}

/* One argument the way Windows programs read it back. */
static void add_arg(wchar_t **line, const wchar_t *arg) {
  size_t n = wcslen(arg), slashes = 0;
  wchar_t *out = xmalloc((2 * n + 4) * sizeof *out), *o = out, *longer;
  *o++ = L'"';
  for (const wchar_t *p = arg; *p; p++) {
    if (*p == L'\\') { slashes++; *o++ = *p; continue; }
    if (*p == L'"') { while (slashes--) *o++ = L'\\'; *o++ = L'\\'; }
    slashes = 0;
    *o++ = *p;
  }
  while (slashes--) *o++ = L'\\';
  *o++ = L'"';
  *o = 0;
  longer = wfmt(L"%ls %ls", *line, out);
  free(*line);
  free(out);
  *line = longer;
}

static int is_file(const wchar_t *p) {
  DWORD a = GetFileAttributesW(p);
  return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}

static void make_dirs(const wchar_t *p) {
  wchar_t *s = wfmt(L"%ls", p);
  for (wchar_t *q = s + 3; *q; q++)
    if (*q == L'\\') { *q = 0; CreateDirectoryW(s, NULL); *q = L'\\'; }
  CreateDirectoryW(s, NULL);
  free(s);
}

/* A small text file (a name, a version), trimmed; NULL when it isn't there. */
static wchar_t *read_small(const wchar_t *path) {
  HANDLE f = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING, 0, NULL);
  char buf[1024];
  DWORD got = 0;
  wchar_t *w;
  int n;
  if (f == INVALID_HANDLE_VALUE) return NULL;
  ReadFile(f, buf, sizeof buf - 1, &got, NULL);
  CloseHandle(f);
  buf[got] = 0;
  while (got && (buf[got - 1] == '\n' || buf[got - 1] == '\r' || buf[got - 1] == ' ')) buf[--got] = 0;
  n = MultiByteToWideChar(CP_UTF8, 0, buf, -1, NULL, 0);
  w = xmalloc((n + 1) * sizeof *w);
  MultiByteToWideChar(CP_UTF8, 0, buf, -1, w, n);
  return w;
}

static void note(const wchar_t *text) {
  HANDLE f = CreateFileW(at.log, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_ALWAYS, 0, NULL);
  SYSTEMTIME t;
  char line[1200];
  DWORD done;
  if (f == INVALID_HANDLE_VALUE) return;
  GetLocalTime(&t);
  snprintf(line, sizeof line, "%04d-%02d-%02d %02d:%02d:%02d starter: %ls\n", t.wYear, t.wMonth, t.wDay, t.wHour,
           t.wMinute, t.wSecond, text);
  WriteFile(f, line, (DWORD)strlen(line), &done, NULL);
  CloseHandle(f);
}

static int find_places(void) {
  wchar_t me[4096], *slash;
  PWSTR local = NULL;
  DWORD n = GetModuleFileNameW(NULL, me, 4096);
  if (!n || n >= 4096) return 0;
  at.exe = wfmt(L"%ls", me);
  if ((slash = wcsrchr(me, L'\\'))) *slash = 0;
  at.app = wfmt(L"%ls", me);
  if (FAILED(SHGetKnownFolderPath(&FOLDERID_LocalAppData, 0, NULL, &local))) return 0;
  at.data = wfmt(L"%ls\\" APP_NAME, local);
  CoTaskMemFree(local);
  at.engines = wfmt(L"%ls\\engines", at.data);
  at.profile = wfmt(L"%ls\\User Data", at.data);
  at.python = wfmt(L"%ls\\python\\python.exe", at.app);
  at.pythonw = wfmt(L"%ls\\python\\pythonw.exe", at.app);
  at.runpy = wfmt(L"%ls\\app\\run.py", at.app);
  at.log = wfmt(L"%ls\\update.log", at.data);
  return 1;
}

/* The engine folder that is ready for this version of the layer, or NULL. */
static wchar_t *ready_engine(void) {
  wchar_t *cur = read_small(wfmt(L"%ls\\current.txt", at.data)), *folder, *mine, *layer;
  int ok;
  if (!cur || !*cur || wcschr(cur, L'\\') || wcschr(cur, L'/') || wcsstr(cur, L"..")) return NULL;
  folder = wfmt(L"%ls\\%ls", at.engines, cur);
  mine = read_small(wfmt(L"%ls\\VERSION", at.app));
  layer = read_small(wfmt(L"%ls\\.layer-version", folder));
  ok = mine && layer && !wcscmp(mine, layer) && is_file(wfmt(L"%ls\\chrome.exe", folder));
  return ok ? folder : NULL;
}

/* The checked engine folder in use, whatever layer it carries, or NULL. */
static wchar_t *current_engine(void) {
  wchar_t *cur = read_small(wfmt(L"%ls\\current.txt", at.data)), *folder;
  if (!cur || !*cur || wcschr(cur, L'\\') || wcschr(cur, L'/') || wcsstr(cur, L"..")) return NULL;
  folder = wfmt(L"%ls\\%ls", at.engines, cur);
  return is_file(wfmt(L"%ls\\chrome.exe", folder)) ? folder : NULL;
}

/* Meerkat's own extension ID (its hold page opens links), from the layer's ids.json; NULL when it can't be read. */
static wchar_t *meerkat_id(void) {
  wchar_t *text = read_small(wfmt(L"%ls\\layer\\ids.json", at.app)), *p, *id;
  if (!text || !(p = wcsstr(text, L"\"meerkat\"")) || !(p = wcschr(p + 9, L'"'))) return NULL;
  p++;
  for (int i = 0; i < 32; i++)
    if (p[i] < L'a' || p[i] > L'p') return NULL;
  if (p[32] != L'"') return NULL;
  id = wfmt(L"%.32ls", p);
  return id;
}

/* Does this start bring something to open: an address or file, a clicked link, or a private window? */
static int opens_something(int argc, wchar_t **argv) {
  for (int i = 1; i < argc; i++)
    if (wcsncmp(argv[i], L"--", 2) || !wcscmp(argv[i], L"--single-argument") || !wcscmp(argv[i], L"--incognito"))
      return 1;
  return 0;
}

static int web_address(const wchar_t *a) { return !_wcsnicmp(a, L"http://", 7) || !_wcsnicmp(a, L"https://", 8); }

/* The raw text after --single-argument in this program's own command line, exactly as Windows gave it, starting with
 * the space after the switch; NULL when there is none. Windows passes a clicked link or file that way ("...exe"
 * --single-argument %1, see dadsfam-meerkat.nsi), and Chromium reads it the same way (base/command_line.cc
 * ParseAsSingleArgument: everything from one character after the switch is the one address, spaces and quotes
 * included), so it goes to the engine unchanged and last, never split or quoted again. */
static const wchar_t *single_argument(void) {
  const wchar_t *line = GetCommandLineW(), *p = line, *hit;
  if (*p == L'"') {                                   /* past this program's own name */
    if (!(p = wcschr(p + 1, L'"'))) return NULL;
    p++;
  } else {
    while (*p && *p != L' ' && *p != L'\t') p++;
  }
  if (!(hit = wcsstr(p, L" --single-argument"))) return NULL;
  hit += wcslen(L" --single-argument");
  return (*hit == 0 || *hit == L' ' || *hit == L'\t') ? hit : NULL;
}

/* Starts a program; out_read (if given) gets its standard output. Returns the process handle or NULL. */
static HANDLE start(const wchar_t *exe, wchar_t *line, DWORD flags, HANDLE *out_read, DWORD *pid) {
  STARTUPINFOW si = { .cb = sizeof si };
  PROCESS_INFORMATION pi;
  SECURITY_ATTRIBUTES sa = { sizeof sa, NULL, TRUE };
  HANDLE r = NULL, w = NULL;
  BOOL ok;
  if (out_read) {
    if (!CreatePipe(&r, &w, &sa, 0)) return NULL;
    SetHandleInformation(r, HANDLE_FLAG_INHERIT, 0);
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdOutput = w;
    si.hStdError = w;
    si.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
  }
  ok = CreateProcessW(exe, line, NULL, NULL, out_read != NULL, flags, NULL, at.app, &si, &pi);
  if (w) CloseHandle(w);
  if (!ok) { if (r) CloseHandle(r); return NULL; }
  CloseHandle(pi.hThread);
  if (out_read) *out_read = r;
  if (pid) *pid = pi.dwProcessId;
  return pi.hProcess;
}

/* ------------------------------------------------------------------------------------------------ the window */

enum { WIDE = 460, HIGH = 300, ID_AGAIN = 1, ID_CLOSE = 2, WM_LINE = WM_APP + 1, WM_OVER };
typedef struct { COLORREF ground, text, muted, track, accent; } Colours;
static const Colours LIGHT = { RGB(0xf6, 0xf9, 0xff), RGB(0x14, 0x21, 0x3d), RGB(0x52, 0x61, 0x7f), RGB(0xdb, 0xe5, 0xf8), RGB(0x1f, 0x63, 0xe0) };
static const Colours DARK = { RGB(0x10, 0x1b, 0x38), RGB(0xe9, 0xef, 0xfc), RGB(0xa6, 0xb6, 0xd8), RGB(0x24, 0x36, 0x66), RGB(0x6f, 0xa4, 0xff) };

static struct {
  HWND window, again, close;
  CRITICAL_SECTION lock;
  Colours c;
  UINT dpi;
  HFONT big, normal, small_one;
  wchar_t text[400], detail[200], problem[800];
  double fraction;
  int over, ok, prepare_only, bring;
  HANDLE child;
} ui;

static int px(double v) { return (int)(v * ui.dpi / 96.0 + 0.5); }

static int dark_windows(void) {
  DWORD v = 1, n = sizeof v;
  RegGetValueW(HKEY_CURRENT_USER, L"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize", L"AppsUseLightTheme",
               RRF_RT_REG_DWORD, NULL, &v, &n);
  return v == 0;
}

/* A string value out of one JSON line from the updater (only the simple strings it writes). */
static int json_text(const char *line, const char *key, wchar_t *out, int room) {
  char want[64], buf[1600], *o = buf;
  const char *p;
  snprintf(want, sizeof want, "\"%s\": \"", key);
  if (!(p = strstr(line, want))) return 0;
  for (p += strlen(want); *p && *p != '"' && o < buf + sizeof buf - 8; p++) {
    if (*p == '\\' && p[1] == 'u' && p[2] && p[3] && p[4] && p[5]) {         /* \u2026 and friends */
      unsigned v = 0;
      sscanf(p + 2, "%4x", &v);
      o += WideCharToMultiByte(CP_UTF8, 0, (wchar_t[]){ (wchar_t)v, 0 }, 1, o, 8, NULL, NULL);
      p += 5;
    } else if (*p == '\\' && p[1]) {
      *o++ = *++p;
    } else {
      *o++ = *p;
    }
  }
  *o = 0;
  MultiByteToWideChar(CP_UTF8, 0, buf, -1, out, room);
  return 1;
}

static DWORD WINAPI worker(void *unused) {
  wchar_t *line = wfmt(L"\"%ls\" -I -B \"%ls\" %ls --pipe", at.python, at.runpy, ui.bring ? L"bring-over" : L"first-run");
  HANDLE out = NULL, p;
  char buf[4096], acc[8192];
  size_t used = 0;
  DWORD got, code = 1;
  int done = 0;
  (void)unused;
  p = start(at.python, line, CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS, &out, NULL);
  if (!p) {
    EnterCriticalSection(&ui.lock);
    wcscpy(ui.problem, L"DadsFam Meerkat's updater couldn't start. Installing DadsFam Meerkat again should fix this.");
    LeaveCriticalSection(&ui.lock);
    PostMessageW(ui.window, WM_OVER, 0, 0);
    return 0;
  }
  ui.child = p;
  while (ReadFile(out, buf, sizeof buf, &got, NULL) && got) {
    for (DWORD i = 0; i < got; i++) {
      if (buf[i] != '\n') { if (used < sizeof acc - 1) acc[used++] = buf[i]; continue; }
      acc[used] = 0;
      used = 0;
      EnterCriticalSection(&ui.lock);
      if (strstr(acc, "\"done\": true")) done = 1;
      if (!json_text(acc, "problem", ui.problem, 800)) {
        char *f = strstr(acc, "\"fraction\": ");
        json_text(acc, "text", ui.text, 400);
        if (!json_text(acc, "detail", ui.detail, 200)) ui.detail[0] = 0;
        if (f) ui.fraction = atof(f + 12);
      }
      LeaveCriticalSection(&ui.lock);
      PostMessageW(ui.window, WM_LINE, 0, 0);
    }
  }
  CloseHandle(out);
  WaitForSingleObject(p, INFINITE);
  GetExitCodeProcess(p, &code);
  CloseHandle(p);
  ui.child = NULL;
  PostMessageW(ui.window, WM_OVER, done && code == 0, 0);
  return 0;
}

static void begin(void) {
  EnterCriticalSection(&ui.lock);
  ui.over = ui.ok = 0;
  ui.fraction = 0;
  ui.problem[0] = ui.detail[0] = 0;
  wcscpy(ui.text, L"Getting ready\x2026");
  LeaveCriticalSection(&ui.lock);
  ShowWindow(ui.again, SW_HIDE);
  ShowWindow(ui.close, SW_HIDE);
  CloseHandle(CreateThread(NULL, 0, worker, NULL, 0, NULL));
  InvalidateRect(ui.window, NULL, TRUE);
}

static void words(HDC dc, HFONT f, COLORREF colour, const wchar_t *s, int x, int y, int w, int h, UINT how) {
  RECT r = { x, y, x + w, y + h };
  HFONT was = SelectObject(dc, f);
  SetTextColor(dc, colour);
  DrawTextW(dc, s, -1, &r, how | DT_NOPREFIX);
  SelectObject(dc, was);
}

static void paint(HDC to) {
  RECT all;
  HDC dc;
  HBITMAP bmp, old;
  HBRUSH b;
  HICON logo = NULL;
  wchar_t text[400], detail[200], problem[800];
  double fraction;
  int bad;
  GetClientRect(ui.window, &all);
  dc = CreateCompatibleDC(to);
  bmp = CreateCompatibleBitmap(to, all.right, all.bottom);
  old = SelectObject(dc, bmp);
  b = CreateSolidBrush(ui.c.ground);
  FillRect(dc, &all, b);
  DeleteObject(b);
  SetBkMode(dc, TRANSPARENT);
  EnterCriticalSection(&ui.lock);
  wcscpy(text, ui.text);
  wcscpy(detail, ui.detail);
  wcscpy(problem, ui.problem);
  fraction = ui.fraction;
  bad = ui.over && !ui.ok;
  LeaveCriticalSection(&ui.lock);
  if (SUCCEEDED(LoadIconWithScaleDown(GetModuleHandleW(NULL), MAKEINTRESOURCEW(1), px(64), px(64), &logo))) {
    DrawIconEx(dc, (all.right - px(64)) / 2, px(26), logo, px(64), px(64), 0, NULL, DI_NORMAL);
    DestroyIcon(logo);
  }
  words(dc, ui.big, ui.c.text, ui.bring ? L"Bringing your things over" : bad ? L"That didn\x2019t work yet" : L"Getting DadsFam Meerkat ready", px(20), px(102), all.right - px(40), px(32),
        DT_CENTER | DT_SINGLELINE | DT_END_ELLIPSIS);
  if (bad) {
    words(dc, ui.normal, ui.c.muted, problem[0] ? problem : L"Something went wrong. Please try again.", px(32), px(140),
          all.right - px(64), px(84), DT_CENTER | DT_WORDBREAK | DT_END_ELLIPSIS);
  } else {
    RECT track = { px(48), px(182), all.right - px(48), px(192) }, fill = track;
    HBRUSH t = CreateSolidBrush(ui.c.track), a = CreateSolidBrush(ui.c.accent);
    HPEN none = SelectObject(dc, GetStockObject(NULL_PEN));
    words(dc, ui.normal, ui.c.muted, text, px(20), px(140), all.right - px(40), px(24), DT_CENTER | DT_SINGLELINE | DT_END_ELLIPSIS);
    SelectObject(dc, t);
    RoundRect(dc, track.left, track.top, track.right, track.bottom, px(10), px(10));
    fill.right = fill.left + (int)((track.right - track.left) * (fraction < 0.02 ? 0.02 : fraction > 1 ? 1 : fraction));
    SelectObject(dc, a);
    RoundRect(dc, fill.left, fill.top, fill.right, fill.bottom, px(10), px(10));
    SelectObject(dc, none);
    DeleteObject(t);
    DeleteObject(a);
    if (detail[0]) words(dc, ui.small_one, ui.c.muted, detail, px(48), px(200), all.right - px(96), px(20), DT_LEFT | DT_SINGLELINE);
    words(dc, ui.small_one, ui.c.muted, ui.bring ? L"Meerkat opens again by itself, with your tabs." :
          L"The engine comes from ungoogled-chromium and is checked first.", px(20),
          px(250), all.right - px(40), px(20), DT_CENTER | DT_SINGLELINE | DT_END_ELLIPSIS);
  }
  BitBlt(to, 0, 0, all.right, all.bottom, dc, 0, 0, SRCCOPY);
  SelectObject(dc, old);
  DeleteObject(bmp);
  DeleteDC(dc);
}

static void arrange(void) {
  int w = px(128), h = px(36), y = px(240), gap = px(10), x = (px(WIDE) - (2 * w + gap)) / 2;
  if (ui.big) { DeleteObject(ui.big); DeleteObject(ui.normal); DeleteObject(ui.small_one); }
  ui.big = CreateFontW(-px(21), 0, 0, 0, 600, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI");
  ui.normal = CreateFontW(-px(14.5), 0, 0, 0, 400, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI");
  ui.small_one = CreateFontW(-px(12.5), 0, 0, 0, 400, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI");
  SendMessageW(ui.again, WM_SETFONT, (WPARAM)ui.normal, TRUE);
  SendMessageW(ui.close, WM_SETFONT, (WPARAM)ui.normal, TRUE);
  SetWindowPos(ui.again, NULL, x, y, w, h, SWP_NOZORDER);
  SetWindowPos(ui.close, NULL, x + w + gap, y, w, h, SWP_NOZORDER);
}

static LRESULT CALLBACK handle(HWND w, UINT m, WPARAM a, LPARAM b) {
  switch (m) {
  case WM_PAINT: {
    PAINTSTRUCT ps;
    HDC dc = BeginPaint(w, &ps);
    paint(dc);
    EndPaint(w, &ps);
    return 0;
  }
  case WM_ERASEBKGND: return 1;
  case WM_DPICHANGED: {
    const RECT *r = (const RECT *)b;
    ui.dpi = HIWORD(a);
    SetWindowPos(w, NULL, r->left, r->top, r->right - r->left, r->bottom - r->top, SWP_NOZORDER | SWP_NOACTIVATE);
    arrange();
    InvalidateRect(w, NULL, FALSE);
    return 0;
  }
  case WM_LINE: {
    int percent = (int)(ui.fraction * 100);
    wchar_t *title = percent > 0 ? wfmt(L"%d%% \x2013 " APP_NAME, percent) : wfmt(APP_NAME);
    SetWindowTextW(w, title);
    free(title);
    InvalidateRect(w, NULL, FALSE);
    return 0;
  }
  case WM_OVER:
    ui.over = 1;
    ui.ok = (int)a || ui.bring;                               /* the browser opens again whatever happened */
    if (ui.ok) { DestroyWindow(w); return 0; }
    SetWindowTextW(w, APP_NAME);
    ShowWindow(ui.again, SW_SHOW);
    ShowWindow(ui.close, SW_SHOW);
    SetFocus(ui.again);
    InvalidateRect(w, NULL, FALSE);
    return 0;
  case WM_COMMAND:
    if (LOWORD(a) == ID_AGAIN && ui.over) begin();
    else if (LOWORD(a) == ID_CLOSE) DestroyWindow(w);
    return 0;
  case WM_CLOSE:
    if (ui.bring && !ui.over) return 0;                           /* it always finishes: the profile is half-way */
    if (!ui.over && ui.child) TerminateProcess(ui.child, 1);      /* what was downloaded so far is kept for next time */
    DestroyWindow(w);
    return 0;
  case WM_DESTROY: PostQuitMessage(0); return 0;
  }
  return DefWindowProcW(w, m, a, b);
}

/* Shows the window while the updater gets an engine ready. 1 when there is one. */
static int prepare_with_window(void) {
  HINSTANCE us = GetModuleHandleW(NULL);
  INITCOMMONCONTROLSEX cc = { sizeof cc, ICC_STANDARD_CLASSES };
  WNDCLASSEXW k = { .cbSize = sizeof k, .lpfnWndProc = handle, .hInstance = us, .hCursor = LoadCursorW(NULL, IDC_ARROW),
                    .hIcon = LoadIconW(us, MAKEINTRESOURCEW(1)), .lpszClassName = L"DadsFamMeerkatReady" };
  DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
  MONITORINFO screen = { .cbSize = sizeof screen };
  RECT r = { 0, 0, 0, 0 };
  BOOL dark = dark_windows();
  MSG msg;
  InitCommonControlsEx(&cc);
  RegisterClassExW(&k);
  InitializeCriticalSection(&ui.lock);
  ui.c = dark ? DARK : LIGHT;
  ui.dpi = 96;
  ui.window = CreateWindowExW(0, k.lpszClassName, APP_NAME, style, CW_USEDEFAULT, CW_USEDEFAULT, WIDE, HIGH, NULL, NULL, us, NULL);
  if (!ui.window) return 0;
  ui.dpi = GetDpiForWindow(ui.window);
  if (!ui.dpi) ui.dpi = 96;
  ui.again = CreateWindowExW(0, L"BUTTON", L"Try again", WS_CHILD | WS_TABSTOP | BS_DEFPUSHBUTTON, 0, 0, 1, 1, ui.window, (HMENU)ID_AGAIN, us, NULL);
  ui.close = CreateWindowExW(0, L"BUTTON", L"Close", WS_CHILD | WS_TABSTOP, 0, 0, 1, 1, ui.window, (HMENU)ID_CLOSE, us, NULL);
  {
    HMODULE dwm = LoadLibraryW(L"dwmapi.dll");
    typedef HRESULT(WINAPI * Set)(HWND, DWORD, LPCVOID, DWORD);
    Set set = dwm ? (Set)(void *)GetProcAddress(dwm, "DwmSetWindowAttribute") : NULL;
    if (set) {
      set(ui.window, 20, &dark, sizeof dark);                 /* dark title bar */
      set(ui.window, 35, &ui.c.ground, sizeof ui.c.ground);   /* its colour (Windows 11) */
    }
  }
  r.right = px(WIDE);
  r.bottom = px(HIGH);
  AdjustWindowRectExForDpi(&r, style, FALSE, 0, ui.dpi);
  GetMonitorInfoW(MonitorFromWindow(ui.window, MONITOR_DEFAULTTOPRIMARY), &screen);
  SetWindowPos(ui.window, NULL, (screen.rcWork.left + screen.rcWork.right - (r.right - r.left)) / 2,
               (screen.rcWork.top + screen.rcWork.bottom - (r.bottom - r.top)) / 2, r.right - r.left, r.bottom - r.top, SWP_NOZORDER);
  arrange();
  begin();
  ShowWindow(ui.window, SW_SHOWNORMAL);
  SetForegroundWindow(ui.window);
  while (GetMessageW(&msg, NULL, 0, 0) > 0)
    if (!IsDialogMessageW(ui.window, &msg)) { TranslateMessage(&msg); DispatchMessageW(&msg); }
  return ui.ok;
}

/* ------------------------------------------------------------------------------------------------ Windows itself */

/* The taskbar name Chromium gives the browser's windows, so that our shortcuts carry the same one and the windows group
 * under a pinned DadsFam Meerkat icon (and pinning a running window pins our shortcut). For a copy outside Program
 * Files the browser's own name is "Chromium." and 26 letters made from this person's Windows account (base32 of the
 * MD5 of the account's SID; ShellUtil::GetBrowserModelId). Because the profile isn't in Chromium's own folder, the
 * windows' name adds the profile: the folder's parent and its own name, letters and digits only ("UserData.Default";
 * shell_integration_win.cc GetProfileIdFromPath). ShellUtil::BuildAppUserModelId then cuts each part to 31 characters,
 * the first 15 and the last 16, so that the whole stays within 64. */
static wchar_t *app_id(void) {
  static const char abc[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  HANDLE tok;
  DWORD n = 0;
  TOKEN_USER *tu;
  LPWSTR sid = NULL;
  char ascii[256], out[32];
  UCHAR md5[16];
  BCRYPT_ALG_HANDLE alg;
  BCRYPT_HASH_HANDLE h;
  int bits = 0, used = 0;
  unsigned buffer = 0;
  if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &tok)) return NULL;
  GetTokenInformation(tok, TokenUser, NULL, 0, &n);
  tu = xmalloc(n);
  if (!GetTokenInformation(tok, TokenUser, tu, n, &n) || !ConvertSidToStringSidW(tu->User.Sid, &sid)) { CloseHandle(tok); return NULL; }
  CloseHandle(tok);
  WideCharToMultiByte(CP_ACP, 0, sid, -1, ascii, sizeof ascii, NULL, NULL);
  LocalFree(sid);
  if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_MD5_ALGORITHM, NULL, 0)) return NULL;
  if (BCryptCreateHash(alg, &h, NULL, 0, NULL, 0, 0) || BCryptHashData(h, (PUCHAR)ascii, (ULONG)strlen(ascii), 0) ||
      BCryptFinishHash(h, md5, 16, 0)) { BCryptCloseAlgorithmProvider(alg, 0); return NULL; }
  BCryptDestroyHash(h);
  BCryptCloseAlgorithmProvider(alg, 0);
  for (int i = 0; i < 16; i++) {
    buffer = (buffer << 8) | md5[i];
    bits += 8;
    while (bits >= 5) { out[used++] = abc[(buffer >> (bits - 5)) & 31]; bits -= 5; }
  }
  if (bits > 0) out[used++] = abc[(buffer << (5 - bits)) & 31];
  out[used] = 0;
  {
    char whole[64];
    size_t n;
    snprintf(whole, sizeof whole, "Chromium.%s", out);            /* 35 characters: cut to 31 */
    n = strlen(whole);
    return n > 31 ? wfmt(L"%.15hs%hs.UserData.Default", whole, whole + n - 16) : wfmt(L"%hs.UserData.Default", whole);
  }
}

static const PROPERTYKEY KEY_APP_ID = { { 0x9F4C2855, 0x9F79, 0x4B39, { 0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3 } }, 5 };

static int shortcut(const KNOWNFOLDERID *where, const wchar_t *name, const wchar_t *args, const wchar_t *words_, const wchar_t *id) {
  IShellLinkW *link;
  IPersistFile *file;
  IPropertyStore *store;
  PWSTR folder = NULL;
  int ok = 0;
  if (FAILED(CoCreateInstance(&CLSID_ShellLink, NULL, CLSCTX_INPROC_SERVER, &IID_IShellLinkW, (void **)&link))) return 0;
  IShellLinkW_SetPath(link, at.exe);
  IShellLinkW_SetWorkingDirectory(link, at.app);
  IShellLinkW_SetArguments(link, args);
  IShellLinkW_SetDescription(link, words_);
  IShellLinkW_SetIconLocation(link, at.exe, 0);
  if (id && SUCCEEDED(IShellLinkW_QueryInterface(link, &IID_IPropertyStore, (void **)&store))) {
    PROPVARIANT v;
    PropVariantInit(&v);
    v.vt = VT_LPWSTR;
    v.pwszVal = CoTaskMemAlloc((wcslen(id) + 1) * sizeof(wchar_t));
    if (v.pwszVal) {
      wcscpy(v.pwszVal, id);
      IPropertyStore_SetValue(store, &KEY_APP_ID, &v);
      IPropertyStore_Commit(store);
    }
    PropVariantClear(&v);
    IPropertyStore_Release(store);
  }
  if (SUCCEEDED(SHGetKnownFolderPath(where, KF_FLAG_CREATE, NULL, &folder)) &&
      SUCCEEDED(IShellLinkW_QueryInterface(link, &IID_IPersistFile, (void **)&file))) {
    wchar_t *path = wfmt(L"%ls\\%ls.lnk", folder, name);
    ok = SUCCEEDED(IPersistFile_Save(file, path, TRUE));
    free(path);
    IPersistFile_Release(file);
  }
  CoTaskMemFree(folder);
  IShellLinkW_Release(link);
  return ok;
}

static int shortcuts(int desktop) {
  wchar_t *id = app_id();
  int ok;
  note(id ? wfmt(L"shortcuts carry the taskbar name %ls", id) : L"the taskbar name couldn't be worked out");
  ok = shortcut(&FOLDERID_Programs, APP_NAME, L"", L"Private, safe web browser with DadsFam's Shield", id) &
           shortcut(&FOLDERID_Programs, L"Make DadsFam Meerkat my default browser", L"--make-default",
                    L"Opens Windows Settings, where you can pick DadsFam Meerkat for web links", NULL);
  if (desktop) ok &= shortcut(&FOLDERID_Desktop, APP_NAME, L"", L"Private, safe web browser with DadsFam's Shield", id);
  return ok;
}

/* The engine keeps its own jump list (right click on the pinned or Start menu icon) under the same taskbar name as our
 * shortcuts (Chromium's jumplist.cc: "New window", "New Incognito window", Most visited, Recently closed). Its entries
 * start the engine's chrome.exe directly, without the starter's --load-extension: with Meerkat closed, they would open
 * the profile without uBlock Origin, the Shield, the start page or the update watcher, and a browser started that way
 * would also take every later start (the extensions are read only when a browser starts). While Meerkat runs, the
 * entries go to the running browser, which has them; so the update watcher takes the list away when the last window
 * has closed (cli.watch), and the engine makes it again while it runs. Quietly nothing where the class isn't there
 * (Wine). 1 when a list was taken away. */
static int clear_jumplist(void) {
  ICustomDestinationList *list = NULL;
  wchar_t *id = app_id();
  HRESULT hr;
  if (!id) return 0;
  if (FAILED(CoCreateInstance(&CLSID_DestinationList, NULL, CLSCTX_INPROC_SERVER, &IID_ICustomDestinationList,
                              (void **)&list)) || !list)
    return 0;
  hr = ICustomDestinationList_DeleteList(list, id);
  ICustomDestinationList_Release(list);
  return SUCCEEDED(hr);
}

static void make_default(void) {
  if ((INT_PTR)ShellExecuteW(NULL, L"open", L"ms-settings:defaultapps?registeredAppUser=DadsFam%20Meerkat", NULL, NULL, SW_SHOWNORMAL) <= 32)
    ShellExecuteW(NULL, L"open", L"ms-settings:defaultapps", NULL, NULL, SW_SHOWNORMAL);
}

/* ------------------------------------------------------------------------------------------------ the start */

static void say_box(const wchar_t *text) { MessageBoxW(NULL, text, APP_NAME, MB_OK | MB_ICONINFORMATION); }

/* A checked DadsFam update waits in updates\ (the updater checked its signature and checksum): the updater checks it
 * once more and hands back its path, and it is installed quietly before the browser starts. */
static int layer_update(void) {
  wchar_t *ready = wfmt(L"%ls\\updates\\ready.txt", at.data), *line, *setup;
  HANDLE out = NULL, p;
  char buf[2048];
  DWORD got = 0, code = 1;
  if (!is_file(ready)) return 0;
  DeleteFileW(ready);                              /* tried once; the updater offers it again after its next look */
  line = wfmt(L"\"%ls\" -I -B \"%ls\" install-update", at.python, at.runpy);
  p = start(at.python, line, CREATE_NO_WINDOW, &out, NULL);
  if (!p) return 0;
  ReadFile(out, buf, sizeof buf - 1, &got, NULL);
  CloseHandle(out);
  WaitForSingleObject(p, 60000);
  GetExitCodeProcess(p, &code);
  CloseHandle(p);
  buf[got] = 0;
  while (got && (buf[got - 1] == '\n' || buf[got - 1] == '\r')) buf[--got] = 0;
  if (code != 0 || got < 5 || _stricmp(buf + got - 4, ".exe")) return 0;
  {
    /* the updater writes the path as UTF-8, whatever Windows' code page is: a user folder can have any letters */
    int n = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, buf, -1, NULL, 0);
    if (n <= 0) { note(L"the update's path couldn't be read"); return 0; }
    setup = xmalloc((size_t)n * sizeof *setup);
    MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, buf, -1, setup, n);
  }
  if (!is_file(setup)) { note(wfmt(L"the update isn't where the updater said: %ls", setup)); return 0; }
  line = wfmt(L"\"%ls\" /S /START", setup);
  note(L"installing a DadsFam Meerkat update");
  p = start(setup, line, 0, NULL, NULL);           /* it starts the browser again when it is done */
  if (!p) return 0;
  CloseHandle(p);
  return 1;
}

/* The switches that start_browser puts on the line itself. */
static int ours(const wchar_t *arg) {
  return !wcscmp(arg, L"--classic-top") || !wcsncmp(arg, L"--enable-features=", 18);
}

static int start_browser(const wchar_t *engine, int argc, wchar_t **argv) {
  wchar_t *exe = wfmt(L"%ls\\chrome.exe", engine), *line = wfmt(L"\"%ls\"", exe), *id = meerkat_id(), *longer;
  wchar_t *ext = wfmt(L"%ls\\extensions\\meerkat,%ls\\extensions\\look,%ls\\extensions\\ublock", engine, engine, engine);
  /* DadsFam's top bar and main menu: there only when they passed the start test on this engine (top.py). --classic-top
   * opens it once with the engine's own bar. Of several --enable-features only the last counts, so they become one. */
  int own_top = is_file(wfmt(L"%ls\\extensions\\menu\\manifest.json", engine));
  wchar_t *features = NULL;
  const wchar_t *single = single_argument();
  HANDLE p;
  DWORD pid = 0;
  add_arg(&line, wfmt(L"--user-data-dir=%ls", at.profile));
  /* A new profile gets the engine's own first run: it takes DadsFam's settings from the engine folder's
   * initial_preferences (layer.py) and signs the ones Windows keeps an eye on, such as DuckDuckGo as the search engine.
   * A Preferences file copied in beforehand would carry no such signature, and on a home PC the engine would put those
   * settings back to its own. Once the profile exists, its first run is over. */
  if (is_file(wfmt(L"%ls\\Default\\Preferences", at.profile))) add_arg(&line, L"--no-first-run");
  add_arg(&line, L"--no-default-browser-check");
  for (int i = 1; i < argc && wcscmp(argv[i], L"--single-argument"); i++) {
    if (!wcscmp(argv[i], L"--classic-top")) own_top = 0;
    if (!wcsncmp(argv[i], L"--enable-features=", 18)) features = argv[i] + 18;
  }
  if (own_top) {
    ext = wfmt(L"%ls,%ls\\extensions\\menu", ext, engine);
    features = features ? wfmt(L"InitialWebUI,WebUIToolbar,%ls", features) : L"InitialWebUI,WebUIToolbar";
  }
  add_arg(&line, wfmt(L"--load-extension=%ls", ext));
  if (features) add_arg(&line, wfmt(L"--enable-features=%ls", features));
  for (int i = 1; i < argc; i++)
    if (!wcscmp(argv[i], L"--incognito")) id = NULL;      /* private windows can't show Meerkat's pages */
  if (single) {
    /* a clicked link or file, as it came; a link goes through Meerkat's hold page, which opens it once uBlock Origin is
     * ready to filter (a page that loaded before that would be loaded twice, and a one-time link used up) */
    for (int i = 1; i < argc && wcscmp(argv[i], L"--single-argument"); i++) if (!ours(argv[i])) add_arg(&line, argv[i]);
    if (id && web_address(single + (*single ? 1 : 0)))
      longer = wfmt(L"%ls --single-argument chrome-extension://%ls/hold.html#%ls", line, id, single + 1);
    else
      longer = wfmt(L"%ls --single-argument%ls", line, single);
    free(line);
    line = longer;
  } else {
    for (int i = 1; i < argc; i++)
      if (!ours(argv[i])) add_arg(&line, id && web_address(argv[i]) ? wfmt(L"chrome-extension://%ls/hold.html#%ls", id, argv[i]) : argv[i]);
  }
  p = start(exe, line, 0, NULL, &pid);
  if (!p) return 0;
  CloseHandle(p);
  /* the regular look for updates while it is open, quietly and at low priority (one per person) */
  if (!GetEnvironmentVariableW(L"DADSFAM_MEERKAT_NO_WATCH", NULL, 0)) {
    wchar_t *w = wfmt(L"\"%ls\" -I -B \"%ls\" watch %lu", at.pythonw, at.runpy, (unsigned long)pid);
    HANDLE q = start(at.pythonw, w, CREATE_NO_WINDOW | DETACHED_PROCESS | BELOW_NORMAL_PRIORITY_CLASS, NULL, NULL);
    if (q) CloseHandle(q);
  }
  return 1;
}

int WINAPI wWinMain(HINSTANCE us, HINSTANCE prev, PWSTR cmd, int show) {
  int argc = 0, rc = 0;
  wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc), *engine;
  (void)us; (void)prev; (void)cmd; (void)show;
  SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
  CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
  if (!argv || !find_places()) return 2;
  make_dirs(at.data);
  if (argc > 1 && !wcscmp(argv[1], L"--version")) { say_box(APP_NAME L" " MK_TEXT); return 0; }
  if (argc > 1 && !wcscmp(argv[1], L"--shortcuts")) return shortcuts(argc > 2 && !wcscmp(argv[2], L"--desktop")) ? 0 : 1;
  if (argc > 1 && !wcscmp(argv[1], L"--make-default")) { make_default(); return 0; }
  if (argc > 1 && !wcscmp(argv[1], L"--clear-jumplist")) {
    if (clear_jumplist()) note(L"the engine's jump list was taken away (Meerkat is closed)");
    CoUninitialize();
    return 0;
  }
  if (argc > 1 && !wcscmp(argv[1], L"--bring-over")) {
    wchar_t *id = meerkat_id(), *again[2] = { argv[0], NULL };
    ui.bring = 1;
    prepare_with_window();
    if (!(engine = current_engine()) || !id) return 1;
    again[1] = wfmt(L"chrome-extension://%ls/import.html#done", id);
    return start_browser(engine, 2, again) ? 0 : 1;
  }
  if (argc > 1 && !wcscmp(argv[1], L"--prepare")) return (ready_engine() || prepare_with_window()) ? 0 : 1;
  /* a waiting DadsFam update is installed quietly at a plain start; a start that brings a link or file (or asks for a
   * private window) opens it now, because the installer starts the browser again without it, and the update waits for
   * the next plain start */
  if (!opens_something(argc, argv) && layer_update()) return 0;
  engine = ready_engine();
  if (!engine) {
    prepare_with_window();
    if (!(engine = ready_engine()) && (engine = current_engine()))
      note(L"DadsFam's layer couldn't be put on again; the browser starts with the one it has");
    if (!engine) {
      note(L"no engine is ready; the browser wasn't started");
      return 1;
    }
  }
  if (!start_browser(engine, argc, argv)) {
    DWORD why = GetLastError();
    note(wfmt(L"the engine didn't start (Windows error %lu)", (unsigned long)why));
    if (why >= ERROR_SYSTEM_INTEGRITY_POLICY_VIOLATION && why <= ERROR_SYSTEM_INTEGRITY_WHQL_NOT_SATISFIED)
      /* a rule on this computer (an App Control policy) only lets signed programs run */
      say_box(L"Windows stopped DadsFam Meerkat's engine from starting: a rule on this computer only lets signed "
              L"programs run, and the engine from ungoogled-chromium isn't signed.");
    else
      say_box(L"DadsFam Meerkat couldn't start its engine. Please try again; if it keeps happening, install DadsFam Meerkat again.");
    rc = 1;
  }
  CoUninitialize();
  return rc;
}
