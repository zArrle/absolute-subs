/* A pretend game: a window with a picture in it.   GenshinImpact.exe x y width height [title [seconds]] */
#include <windows.h>
#include <shellapi.h>

static int night;                             /* called "...Star Rail": another picture, to tell the two apart */

static LRESULT CALLBACK proc(HWND w, UINT m, WPARAM a, LPARAM b)
{
    if (m == WM_DESTROY) {
        PostQuitMessage(0);
        return 0;
    }
    if (m == WM_TIMER) {
        DestroyWindow(w);
        return 0;
    }
    if (m == WM_ERASEBKGND)
        return 1;
    if (m == WM_PAINT) {                      /* a sky, and a meadow below it (both.py knows the colours) */
        PAINTSTRUCT p;
        RECT r;
        HDC screen = BeginPaint(w, &p), d = CreateCompatibleDC(screen);
        GetClientRect(w, &r);
        /* all at once: painted row by row, now and then one row was missing on GitHub's computers */
        HBITMAP picture = CreateCompatibleBitmap(screen, r.right, r.bottom), before = SelectObject(d, picture);
        for (int y = 0; y < r.bottom; y++) {
            int t = 255 * y / r.bottom, meadow = y * 3 > r.bottom * 2;
            RECT row = {0, y, r.right, y + 1};
            COLORREF day = meadow ? RGB(60 + t / 8, 110 - t / 8, 70) : RGB(70 + t / 2, 120 + t / 3, 200);
            COLORREF dark = meadow ? RGB(40 + t / 8, 44 + t / 8, 60 + t / 8) : RGB(24 + t / 4, 20 + t / 5, 60 + t / 3);
            HBRUSH c = CreateSolidBrush(night ? dark : day);
            FillRect(d, &row, c);
            DeleteObject(c);
        }
        BitBlt(screen, 0, 0, r.right, r.bottom, d, 0, 0, SRCCOPY);
        SelectObject(d, before);
        DeleteObject(picture);
        DeleteDC(d);
        EndPaint(w, &p);
        return 0;
    }
    return DefWindowProcW(w, m, a, b);
}

int main(void)
{
    int n;
    wchar_t **v = CommandLineToArgvW(GetCommandLineW(), &n);
    if (n < 5)
        return 2;
    SetProcessDPIAware();
    night = n > 5 && wcsstr(v[5], L"Star Rail") != NULL;
    WNDCLASSW c = {CS_HREDRAW | CS_VREDRAW, proc, 0, 0, GetModuleHandleW(NULL), NULL,
                   LoadCursorW(NULL, (LPCWSTR)IDC_ARROW), NULL, NULL, L"UnityWndClass"};
    RegisterClassW(&c);
    HWND w = CreateWindowExW(0, c.lpszClassName, n > 5 ? v[5] : L"Genshin Impact", WS_POPUP | WS_VISIBLE,
                             _wtoi(v[1]), _wtoi(v[2]), _wtoi(v[3]), _wtoi(v[4]), NULL, NULL, c.hInstance, NULL);
    keybd_event(VK_MENU, 0, 0, 0);            /* Windows lets a program to the front after a key was pressed */
    keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0);
    SetForegroundWindow(w);
    /* A game has many threads. One with a single thread left is taken for a game that hangs after it was closed */
    CreateThread(NULL, 0, (LPTHREAD_START_ROUTINE)(void *)Sleep, (void *)(ULONG_PTR)INFINITE, 0, NULL);
    if (n > 6)
        SetTimer(w, 1, 1000 * _wtoi(v[6]), NULL);
    MSG m;
    while (GetMessageW(&m, NULL, 0, 0) > 0) {
        TranslateMessage(&m);
        DispatchMessageW(&m);
    }
    return 0;
}
