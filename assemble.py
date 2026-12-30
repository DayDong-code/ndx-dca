# -*- coding: utf-8 -*-
"""组装最终页面：注入快照JSON + 生成图标 + 图标内联data URI（单文件完全自包含）"""
import json, os, re, base64, math, hashlib, datetime, sys
from urllib.parse import quote
# PIL/numpy 只在重绘图标时才需要（见下），延迟导入：日常部署无需安装依赖、少一个失败点
BJ = datetime.timezone(datetime.timedelta(hours=8), 'Asia/Shanghai')

ART = os.path.dirname(os.path.abspath(__file__)) + '/'
OUT = ART
os.makedirs(OUT, exist_ok=True)

snap_raw = json.loads(open(ART + 'snap.json').read())
# ---- 完整性校验：任一指数缺失/数据过少就让构建失败，绝不部署残缺页面 ----
for _k in ('ndx', 'spx'):
    _v = (snap_raw.get('idx') or {}).get(_k) or {}
    if len(_v.get('days') or []) < 200 or len(_v.get('days') or []) != len(_v.get('closes') or []):
        print('!! 快照中 %s 数据不完整，组装中止' % _k); sys.exit(1)
# ---- 性能优化：新闻数据从主快照剥离，单独输出 news.json（首屏不再内联 ~22KB）----
news_data = snap_raw.pop('news', {'jin10': [], 'sina': []})
if not (news_data.get('jin10') or news_data.get('sina')) and os.path.exists(ART + 'news.json'):
    # 本次没抓到新闻时保留上一份 news.json，不要用空列表覆盖
    print('本次快照无新闻，保留现有 news.json')
else:
    with open(ART + 'news.json', 'w', encoding='utf-8') as f:
        json.dump(news_data, f, ensure_ascii=False, separators=(',', ':'))
# 主快照保留一个空壳占位，兼容旧模板里的 SNAP.news.xxx 访问
snap_raw['news'] = {'jin10': [], 'sina': []}
snap = json.dumps(snap_raw, ensure_ascii=False, separators=(',', ':'))
# 嵌入 <script> 前转义，防止外部文本里的 </script> 等提前闭合脚本（XSS 防护）
snap = snap.replace('</', '<\\/').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')

tpl = open(ART + 'template.html', encoding='utf-8').read()
assert '__SNAP__' in tpl, 'template.html 缺少 __SNAP__ 占位符'
html = tpl.replace('__SNAP__', snap)
# 版本号 = 北京时间当天日期（与 workflow 校验口径一致）
_ver = datetime.datetime.now(BJ).strftime('%Y.%m.%d')
html = re.sub(r'x-app-ver"\s*content="[^"]*"', 'x-app-ver" content="%s"' % _ver, html)

# ---- 生成 App 图标 512x512（支付宝蓝渐变 + 高级增长图案）----
# 图标是静态资产：已存在时默认跳过重绘（FORCE_ICONS=1 强制重绘），
# 这样日常部署不需要 PIL/numpy，也不会产生无谓的二进制变更。
_icons_exist = all(os.path.exists(OUT + ('icon-%d.webp' % _s)) for _s in (180, 192, 512))
if _icons_exist and os.environ.get('FORCE_ICONS') != '1':
    print('图标已存在，跳过重绘（FORCE_ICONS=1 可强制）')
    icon_files = [(180, 'icon-180.webp', 'image/webp'),
                  (192, 'icon-192.webp', 'image/webp'),
                  (512, 'icon-512.webp', 'image/webp')]
else:
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    import numpy as np
    W = 512
    # 支付宝蓝对角渐变（左上偏亮、右下偏深，模拟光照）
    C_top = (50, 145, 255)
    C_bot = (13, 92, 220)
    yy, xx = np.mgrid[0:W, 0:W]
    t = (xx + yy) / (2.0 * W)
    r = (C_top[0] + (C_bot[0] - C_top[0]) * t).astype(np.uint8)
    g = (C_top[1] + (C_bot[1] - C_top[1]) * t).astype(np.uint8)
    b = (C_top[2] + (C_bot[2] - C_top[2]) * t).astype(np.uint8)
    img = Image.fromarray(np.dstack([r, g, b]).astype(np.uint8), 'RGB')
    # 左上柔光（玻璃质感）
    hl = Image.new('RGBA', (W, W), (255, 255, 255, 0))
    hm = Image.new('L', (W, W), 0)
    ImageDraw.Draw(hm).ellipse([-120, -120, 310, 310], fill=60)
    hm = hm.filter(ImageFilter.GaussianBlur(80))
    hl.putalpha(hm)
    img = Image.alpha_composite(img.convert('RGBA'), hl).convert('RGB')
    # 右下暗角（体积感）
    sh = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    sm = Image.new('L', (W, W), 0)
    ImageDraw.Draw(sm).ellipse([W - 310, W - 310, W + 110, W + 110], fill=75)
    sm = sm.filter(ImageFilter.GaussianBlur(80))
    sh.putalpha(sm)
    img = Image.alpha_composite(img.convert('RGBA'), sh).convert('RGB')
    # 圆角遮罩
    mask = Image.new('L', (W, W), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, W, W], radius=112, fill=255)
    icon = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    icon.paste(img, (0, 0), mask)
    di = ImageDraw.Draw(icon)
    # 主体：白色「100」
    try:
        fnt = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 162)
    except Exception:
        fnt = ImageFont.load_default()
    # 柔和投影（gaussian blur 才有高级感）
    txt_layer = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    td = ImageDraw.Draw(txt_layer)
    td.text((W // 2 + 4, 190 + 5), '100', font=fnt, fill=(6, 42, 115, 200), anchor='mm')
    txt_layer = txt_layer.filter(ImageFilter.GaussianBlur(7))
    icon = Image.alpha_composite(icon, txt_layer)
    di = ImageDraw.Draw(icon)
    di.text((W // 2, 190), '100', font=fnt, fill=(255, 255, 255, 255), anchor='mm')
    # 优雅上升曲线
    pts = []
    n = 32
    for i in range(n):
        x = 96 + i * ((W - 96 - 96) / (n - 1))
        y = 428 - 145 * (i / (n - 1)) + 14 * math.sin(i / (n - 1) * math.pi)
        pts.append((x, y))
    # 曲线发光层（柔和光带）
    glow_layer = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer)
    gd.line(pts, fill=(255, 255, 255, 100), width=22, joint='curve')
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(10))
    icon = Image.alpha_composite(icon, glow_layer)
    di = ImageDraw.Draw(icon)
    # 曲线主体
    di.line(pts, fill=(255, 255, 255, 235), width=10, joint='curve')
    # 起点小圆点
    di.ellipse([pts[0][0] - 8, pts[0][1] - 8, pts[0][0] + 8, pts[0][1] + 8], fill=(255, 255, 255, 230))
    # 末端增长箭头（沿切线方向的 chevron）
    p0, p1 = pts[-2], pts[-1]
    ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    L = 26
    for dphi in (math.radians(150), math.radians(210)):
        ax = p1[0] + L * math.cos(ang + dphi)
        ay = p1[1] + L * math.sin(ang + dphi)
        di.line([p1, (ax, ay)], fill=(255, 255, 255, 255), width=12, joint='curve')
    icon.save(OUT + 'icon-ndx100.png')
    print('icon saved:', os.path.getsize(OUT + 'icon-ndx100.png') // 1024, 'KB')

    # ---- 性能优化：图标输出为小体积 WebP 多尺寸，外链而非内联 base64 ----
    #    旧做法把 113KB PNG base64 内联两次 + manifest 中二次百分号编码（250KB），共占 73% 体积。
    from PIL import features
    use_webp = features.check('webp')
    src_icon = Image.open(OUT + 'icon-ndx100.png').convert('RGBA')
    icon_files = []
    for size in (180, 192, 512):
        im2 = src_icon.resize((size, size), Image.LANCZOS)
        if use_webp:
            name = f'icon-{size}.webp'
            im2.save(OUT + name, 'WEBP', quality=90, method=6)
        else:
            name = f'icon-{size}.png'
            im2.save(OUT + name, 'PNG', optimize=True)
        icon_files.append((size, name, 'image/webp' if use_webp else 'image/png'))
    for s, n, _t in icon_files:
        print(f'  icon {n}: {os.path.getsize(OUT + n) / 1024:.1f} KB')

# ---- manifest 独立文件（不再 data URI 二次编码）----
manifest = {
    "name": "纳指100指数定投工作台", "short_name": "纳指100定投",
    "start_url": ".", "scope": "./", "display": "standalone",
    "background_color": "#eaf3fd", "theme_color": "#1677ff",
    "icons": [{"src": n, "sizes": f"{s}x{s}", "type": t} for s, n, t in icon_files if s != 180],
}
with open(OUT + 'manifest.json', 'w', encoding='utf-8') as f:
    json.dump(manifest, f, ensure_ascii=False, separators=(',', ':'))
print('  manifest.json:', os.path.getsize(OUT + 'manifest.json'), 'B')

# ---- Service Worker 缓存版本 = 内容哈希：内容没变就不升版、不强制刷新已打开页面 ----
_sw_path = OUT + 'sw.js'
_sw_src = open(_sw_path, encoding='utf-8').read() if os.path.exists(_sw_path) else ''
_sw_norm = re.sub(r"CACHE\s*=\s*'[^']*'", "CACHE=''", _sw_src)
_news_bytes = open(OUT + 'news.json', 'rb').read() if os.path.exists(OUT + 'news.json') else b''
_hash = hashlib.sha256(
    re.sub(r'sw\.js\?v=[^\'"]*', 'sw.js', html).encode('utf-8')
    + _news_bytes + _sw_norm.encode('utf-8')).hexdigest()[:10]
html = re.sub(r'sw\.js\?v=[^\'"]*', 'sw.js?v=' + _hash, html)
if _sw_src:
    _sw_new = re.sub(r"CACHE\s*=\s*'[^']*'", "CACHE = 'ndx-dca-%s'" % _hash, _sw_src)
    if _sw_new != _sw_src:
        open(_sw_path, 'w', encoding='utf-8').write(_sw_new)
    print('SW 缓存版本: ndx-dca-%s' % _hash)

with open(OUT + 'index.html', 'w', encoding='utf-8') as f:
    f.write(html)
print('html KB:', os.path.getsize(OUT + 'index.html') // 1024)
# 校验：确认 base64 大图标与 manifest data URI 已彻底移除
h = open(OUT + 'index.html', encoding='utf-8').read()
assert 'data:image/png;base64' not in h, '仍有内联 base64 图标'
assert 'application/manifest+json' not in h, '仍有 manifest data URI'
print('校验通过：无内联 base64 图标 | manifest 已外链 | 快照 KB:',
      round(len(snap.encode()) / 1024, 1), '| news.json KB:',
      round(os.path.getsize(OUT + 'news.json') / 1024, 1))
