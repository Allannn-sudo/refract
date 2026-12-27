#pragma once

typedef struct { double x, y; } Spot;

// 面板坐标（竖屏，左上原点）→ 屏幕坐标。90：界面顶边在面板左边（J81 上机点四角验证过）
static Spot orient(int rotation, Spot s) {
    switch (rotation) {
    case 90: return (Spot){1 - s.y, s.x};
    case 180: return (Spot){1 - s.x, 1 - s.y};
    case 270: return (Spot){s.y, 1 - s.x};
    default: return s;
    }
}

// 两指位移已经过 orient，转屏后物理像素的横纵比例也须一起交换。
static inline Spot scroll_pixels(int angle, double dx, double dy) {
#ifdef PANEL_WIDTH
    int sideways = angle == 90 || angle == 270;
    return (Spot){dx * (sideways ? PANEL_HEIGHT : PANEL_WIDTH),
                  dy * (sideways ? PANEL_WIDTH : PANEL_HEIGHT)};
#else
    (void)angle;
    return (Spot){dx * 2048.0, dy * 2048.0};  // J81 原有手感
#endif
}
