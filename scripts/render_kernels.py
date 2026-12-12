"""render.py の重い部分(パーツの変形と重ね・キャラの後処理・色の仕上げ・8bit 化)を numba で 1 回の処理にまとめたもの。

どれも元の numpy / OpenCV の計算と同じ順番・同じ float32 で計算する(差は 1/255 以下)。
コンパイル結果は scripts/__pycache__ に残るので、2 回目からは読み込むだけ(1 秒弱)。
"""
import numpy as np
from numba import njit


@njit(cache=True, nogil=True, inline="always")
def _px_over(dst, Y, X, src, mx, my, s, use_sh, alpha):
    """src を (mx, my) で cv2.remap(INTER_LINEAR、外は 0)と同じく双線形で引き、影の係数 s・alpha を掛けて
    dst[Y, X] に重ねる。4 点とも外か透明なら何もしない"""
    f = np.float32
    one = f(1.0)
    zero = f(0.0)
    sh_, sw_ = src.shape[0], src.shape[1]
    x0 = np.int64(np.floor(mx))
    y0 = np.int64(np.floor(my))
    if x0 >= sw_ or x0 + 1 < 0 or y0 >= sh_ or y0 + 1 < 0:
        return
    ax = mx - f(x0)
    ay = my - f(y0)
    bx = one - ax
    by = one - ay
    if x0 >= 0 and y0 >= 0 and x0 + 1 < sw_ and y0 + 1 < sh_:
        a00 = src[y0, x0, 3]
        a01 = src[y0, x0 + 1, 3]
        a10 = src[y0 + 1, x0, 3]
        a11 = src[y0 + 1, x0 + 1, 3]
        if a00 == zero and a01 == zero and a10 == zero and a11 == zero:
            return
        o3 = (a00 * bx + a01 * ax) * by + (a10 * bx + a11 * ax) * ay
        o0 = (src[y0, x0, 0] * bx + src[y0, x0 + 1, 0] * ax) * by + (src[y0 + 1, x0, 0] * bx + src[y0 + 1, x0 + 1, 0] * ax) * ay
        o1 = (src[y0, x0, 1] * bx + src[y0, x0 + 1, 1] * ax) * by + (src[y0 + 1, x0, 1] * bx + src[y0 + 1, x0 + 1, 1] * ax) * ay
        o2 = (src[y0, x0, 2] * bx + src[y0, x0 + 1, 2] * ax) * by + (src[y0 + 1, x0, 2] * bx + src[y0 + 1, x0 + 1, 2] * ax) * ay
    else:                                           # 端: 外の点は 0
        in00 = x0 >= 0 and y0 >= 0
        in01 = x0 + 1 < sw_ and y0 >= 0
        in10 = x0 >= 0 and y0 + 1 < sh_
        in11 = x0 + 1 < sw_ and y0 + 1 < sh_
        o0 = zero
        o1 = zero
        o2 = zero
        o3 = zero
        for c in range(4):
            p00 = src[y0, x0, c] if in00 else zero
            p01 = src[y0, x0 + 1, c] if in01 else zero
            p10 = src[y0 + 1, x0, c] if in10 else zero
            p11 = src[y0 + 1, x0 + 1, c] if in11 else zero
            v = (p00 * bx + p01 * ax) * by + (p10 * bx + p11 * ax) * ay
            if c == 0:
                o0 = v
            elif c == 1:
                o1 = v
            elif c == 2:
                o2 = v
            else:
                o3 = v
        if o3 == zero and o0 == zero and o1 == zero and o2 == zero:
            return
    if use_sh:
        o0 *= s
        o1 *= s
        o2 *= s
    if alpha != one:
        o0 *= alpha
        o1 *= alpha
        o2 *= alpha
        o3 *= alpha
    ia = one - o3
    dst[Y, X, 0] = dst[Y, X, 0] * ia + o0
    dst[Y, X, 1] = dst[Y, X, 1] * ia + o1
    dst[Y, X, 2] = dst[Y, X, 2] * ia + o2
    dst[Y, X, 3] = dst[Y, X, 3] * ia + o3


@njit(cache=True, nogil=True)
def _remap_over(dst, oy, ox, h, w, gmx, gmy, src, shg, use_sh, alpha, sat, B):
    """4px おきの逆写像(gmx, gmy)を線形に広げて src を引き、dst[oy:, ox:] に重ねる(cv2.remap の INTER_LINEAR・外は 0 と同じ双線形)。
    sat は src の不透明な画素がある B px 角のブロックの累積和。4x4 のマスの 4 隅が指す範囲に
    不透明なブロックがなければ、そのマスは丸ごと飛ばす(描いても何も変わらない)"""
    f = np.float32
    one = f(1.0)
    zero = f(0.0)
    gh, gw = gmx.shape
    sh_, sw_ = src.shape[0], src.shape[1]
    rx = np.empty(gw, np.float32)
    ry = np.empty(gw, np.float32)
    rs = np.empty(gw, np.float32)
    ncell = (w + 3) >> 2
    skip = np.zeros(ncell, np.bool_)
    for yy in range(h):
        j = yy >> 2
        fy = f((yy & 3) * 0.25)
        j0 = min(j, gh - 1)
        j1 = min(j + 1, gh - 1)
        if (yy & 3) == 0:                                   # このマスの行の、飛ばしてよいマス
            for i in range(ncell):
                i0 = min(i, gw - 1)
                i1 = min(i + 1, gw - 1)
                xl = min(min(gmx[j0, i0], gmx[j0, i1]), min(gmx[j1, i0], gmx[j1, i1]))
                xh = max(max(gmx[j0, i0], gmx[j0, i1]), max(gmx[j1, i0], gmx[j1, i1]))
                yl = min(min(gmy[j0, i0], gmy[j0, i1]), min(gmy[j1, i0], gmy[j1, i1]))
                yh = max(max(gmy[j0, i0], gmy[j0, i1]), max(gmy[j1, i0], gmy[j1, i1]))
                xa = np.int64(np.floor(xl)) - 1
                xb = np.int64(np.floor(xh)) + 2
                ya = np.int64(np.floor(yl)) - 1
                yb = np.int64(np.floor(yh)) + 2
                if xb < 0 or xa > sw_ - 1 or yb < 0 or ya > sh_ - 1:
                    skip[i] = True
                    continue
                bx0 = max(xa, 0) // B
                bx1 = min(xb, sw_ - 1) // B
                by0 = max(ya, 0) // B
                by1 = min(yb, sh_ - 1) // B
                skip[i] = (sat[by1 + 1, bx1 + 1] - sat[by0, bx1 + 1] - sat[by1 + 1, bx0] + sat[by0, bx0]) == 0
        for i in range(gw):                                 # 格子の行を先に縦方向で補間
            rx[i] = gmx[j0, i] * (one - fy) + gmx[j1, i] * fy
            ry[i] = gmy[j0, i] * (one - fy) + gmy[j1, i] * fy
            if use_sh:
                rs[i] = shg[j0, i] * (one - fy) + shg[j1, i] * fy
        for xx in range(w):
            i = xx >> 2
            if skip[i]:
                continue                                    # 描いても何も変わらないマス
            fx = f((xx & 3) * 0.25)
            i0 = min(i, gw - 1)
            i1 = min(i + 1, gw - 1)
            mx = rx[i0] * (one - fx) + rx[i1] * fx
            my = ry[i0] * (one - fx) + ry[i1] * fx
            x0 = np.int64(np.floor(mx))
            y0 = np.int64(np.floor(my))
            if x0 >= sw_ or x0 + 1 < 0 or y0 >= sh_ or y0 + 1 < 0:
                continue                                    # 4 点とも外
            ax = mx - f(x0)
            ay = my - f(y0)
            bx = one - ax
            by = one - ay
            if x0 >= 0 and y0 >= 0 and x0 + 1 < sw_ and y0 + 1 < sh_:
                a00 = src[y0, x0, 3]
                a01 = src[y0, x0 + 1, 3]
                a10 = src[y0 + 1, x0, 3]
                a11 = src[y0 + 1, x0 + 1, 3]
                if a00 == zero and a01 == zero and a10 == zero and a11 == zero:
                    continue                                # 元が透明
                o3 = (a00 * bx + a01 * ax) * by + (a10 * bx + a11 * ax) * ay
                o0 = (src[y0, x0, 0] * bx + src[y0, x0 + 1, 0] * ax) * by + (src[y0 + 1, x0, 0] * bx + src[y0 + 1, x0 + 1, 0] * ax) * ay
                o1 = (src[y0, x0, 1] * bx + src[y0, x0 + 1, 1] * ax) * by + (src[y0 + 1, x0, 1] * bx + src[y0 + 1, x0 + 1, 1] * ax) * ay
                o2 = (src[y0, x0, 2] * bx + src[y0, x0 + 1, 2] * ax) * by + (src[y0 + 1, x0, 2] * bx + src[y0 + 1, x0 + 1, 2] * ax) * ay
            else:                                           # 端: 外の点は 0
                in00 = x0 >= 0 and y0 >= 0
                in01 = x0 + 1 < sw_ and y0 >= 0
                in10 = x0 >= 0 and y0 + 1 < sh_
                in11 = x0 + 1 < sw_ and y0 + 1 < sh_
                o0 = zero
                o1 = zero
                o2 = zero
                o3 = zero
                for c in range(4):
                    p00 = src[y0, x0, c] if in00 else zero
                    p01 = src[y0, x0 + 1, c] if in01 else zero
                    p10 = src[y0 + 1, x0, c] if in10 else zero
                    p11 = src[y0 + 1, x0 + 1, c] if in11 else zero
                    v = (p00 * bx + p01 * ax) * by + (p10 * bx + p11 * ax) * ay
                    if c == 0:
                        o0 = v
                    elif c == 1:
                        o1 = v
                    elif c == 2:
                        o2 = v
                    else:
                        o3 = v
                if o3 == zero and o0 == zero and o1 == zero and o2 == zero:
                    continue
            if use_sh:
                s = rs[i0] * (one - fx) + rs[i1] * fx
                o0 *= s
                o1 *= s
                o2 *= s
            if alpha != one:
                o0 *= alpha
                o1 *= alpha
                o2 *= alpha
                o3 *= alpha
            ia = one - o3
            dst[oy + yy, ox + xx, 0] = dst[oy + yy, ox + xx, 0] * ia + o0
            dst[oy + yy, ox + xx, 1] = dst[oy + yy, ox + xx, 1] * ia + o1
            dst[oy + yy, ox + xx, 2] = dst[oy + yy, ox + xx, 2] * ia + o2
            dst[oy + yy, ox + xx, 3] = dst[oy + yy, ox + xx, 3] * ia + o3


@njit(cache=True, nogil=True)
def _over_into(dst, oy, ox, src, alpha):
    """premultiplied src(4ch)に alpha を掛けて dst[oy:, ox:](3ch か 4ch)に重ねる"""
    one = np.float32(1.0)
    h, w = src.shape[0], src.shape[1]
    nc = dst.shape[2]
    sc = alpha != one
    for y in range(h):
        for x in range(w):
            a = src[y, x, 3]
            if a == 0 and src[y, x, 0] == 0 and src[y, x, 1] == 0 and src[y, x, 2] == 0:
                continue                                    # 何も重ならない
            if sc:
                a = a * alpha
            ia = one - a
            for c in range(nc):
                v = src[y, x, c]
                if sc:
                    v = v * alpha
                dst[oy + y, ox + x, c] = dst[oy + y, ox + x, c] * ia + v


@njit(cache=True, nogil=True)
def _over_mask(dst, oy, ox, src, m):
    """premultiplied src(4ch)を m(HxWx1 の不透明度)の形で切り抜いて dst[oy:, ox:] に重ねる(クリッピングマスク)"""
    one = np.float32(1.0)
    h, w = src.shape[0], src.shape[1]
    nc = dst.shape[2]
    for y in range(h):
        for x in range(w):
            k = m[y, x, 0]
            if k == 0:
                continue
            if src[y, x, 3] == 0 and src[y, x, 0] == 0 and src[y, x, 1] == 0 and src[y, x, 2] == 0:
                continue
            ia = one - src[y, x, 3] * k
            for c in range(nc):
                dst[oy + y, ox + x, c] = dst[oy + y, ox + x, c] * ia + src[y, x, c] * k


@njit(cache=True, nogil=True)
def _shade_atop(nb, sb, m):
    """首の肌(nb)に、あごの下の影(sb)を m の形の中だけ乗せる(source-atop: nb の不透明度は変えない)"""
    one = np.float32(1.0)
    h, w = nb.shape[0], nb.shape[1]
    for y in range(h):
        for x in range(w):
            sa = sb[y, x, 3] * m[y, x, 0]
            if sa == 0:
                continue
            k = m[y, x, 0] * nb[y, x, 3]
            for c in range(4):
                nb[y, x, c] = sb[y, x, c] * k + nb[y, x, c] * (one - sa)


@njit(cache=True, nogil=True)
def _hair_over(buf, oy, ox, hb, bl):
    """前髪(hb)の落ち影(ぼかした形を右下に 6,14 ずらす)を buf に落としてから前髪を重ねる"""
    f = np.float32
    one = f(1.0)
    h, w = hb.shape[0], hb.shape[1]
    srow = np.zeros(w, np.float32)                  # 影の元 bl[y - 14, x - 6](画面外は 0)
    for y in range(h):
        brow = buf[oy + y, ox:ox + w].reshape(w * 4)
        hrow = hb[y].reshape(w * 4)
        if y >= 14:
            srow[6:] = bl[y - 14, :w - 6]
        for x in range(w):
            ha = hrow[4 * x + 3]
            ia = one - ha
            s = srow[x] * ia
            m0 = (one - s * f(0.3)) * ia
            m1 = (one - s * f(0.38)) * ia
            m2 = (one - s * f(0.17)) * ia
            brow[4 * x] = brow[4 * x] * m0 + hrow[4 * x]
            brow[4 * x + 1] = brow[4 * x + 1] * m1 + hrow[4 * x + 1]
            brow[4 * x + 2] = brow[4 * x + 2] * m2 + hrow[4 * x + 2]
            brow[4 * x + 3] = brow[4 * x + 3] * ia + ha


@njit(cache=True, nogil=True)
def _bg_init(out, BG1M, DOTS, oy, ox, BG):
    """背景: (1 - BG) * 0.38 * 水玉(ずらして) + BG。BG・BG1M は縦のグラデーションなので行ごとの値(H, 3)。
    (numba は、行ごとに切り出した配列を 0 から数える添字で読み書きすると SIMD になる。以下の処理も同じ書き方)"""
    H_, W_ = out.shape[0], out.shape[1]
    for y in range(H_):
        m0, m1, m2 = BG1M[y, 0], BG1M[y, 1], BG1M[y, 2]
        g0, g1, g2 = BG[y, 0], BG[y, 1], BG[y, 2]
        drow = DOTS[oy + y, ox:ox + W_]
        orow = out[y].reshape(W_ * 3)
        for x in range(W_):
            d = drow[x]
            orow[3 * x] = m0 * d + g0
            orow[3 * x + 1] = m1 * d + g1
            orow[3 * x + 2] = m2 * d + g2


@njit(cache=True, nogil=True)
def _char_bbox(buf):
    """アルファが 0 より大きい範囲(端を含む)。何もなければ -1"""
    H_, W_ = buf.shape[0], buf.shape[1]
    y0 = -1
    for y in range(H_):
        for x in range(W_):
            if buf[y, x, 3] > 0:
                y0 = y
                break
        if y0 >= 0:
            break
    if y0 < 0:
        return -1, -1, -1, -1
    y1 = y0
    for y in range(H_ - 1, y0 - 1, -1):
        hit = False
        for x in range(W_):
            if buf[y, x, 3] > 0:
                hit = True
                break
        if hit:
            y1 = y
            break
    x0 = W_
    x1 = -1
    for y in range(y0, y1 + 1):                # 左右は、いまの範囲より外だけ見ればよい
        for x in range(0, x0):
            if buf[y, x, 3] > 0:
                x0 = x
                break
        for x in range(W_ - 1, x1, -1):
            if buf[y, x, 3] > 0:
                x1 = x
                break
    return y0, y1, x0, x1


@njit(cache=True, nogil=True)
def _char_alpha(buf, oy, ox, A, Aq):
    """キャラの範囲のアルファを取り出す。Aq は 65535 倍に丸めた整数(白フチの最小・最大はこちらで計算する。
    丸めは単調なので最小・最大と順番を入れ替えても同じで、誤差は 1/131070 以下)"""
    ch, cw = A.shape[0], A.shape[1]
    for y in range(ch):
        brow = buf[oy + y, ox:ox + cw].reshape(cw * 4)
        arow = A[y]
        qrow = Aq[y]
        for x in range(cw):
            a = brow[4 * x + 3]
            arow[x] = a
            q = a * np.float32(65535.0) + np.float32(0.5)
            q = min(max(q, np.float32(0.0)), np.float32(65535.0))
            qrow[x] = np.uint16(q)


@njit(cache=True, nogil=True)
def _post_char(fr, oy, ox, buf, A, A0, sh, ol, col, rich, crh):
    """リムライト → 影 → 白フチ → キャラを重ねる。rich のときは 0..1 に切ったキャラの色を
    2x2 の平均(cv2.INTER_AREA と同じ足し順)で crh に書く(ブルームの元)。ol は 65535 倍の値"""
    f = np.float32
    one = f(1.0)
    zero = f(0.0)
    ch, cw = A.shape[0], A.shape[1]
    k0, k1, k2 = col[0], col[1], col[2]
    crow = np.zeros(cw * 3, np.float32)
    srow = np.zeros(cw, np.float32)                 # リムの元 A0[y - 8, x + 9](画面外は 0)
    for y in range(ch):
        frow = fr[oy + y, ox:ox + cw].reshape(cw * 3)
        brow = buf[oy + y, ox:ox + cw].reshape(cw * 4)
        arow = A[y]
        shrow = sh[y]
        olrow = ol[y]
        if rich and y >= 8:
            srow[:cw - 9] = A0[y - 8, 9:]
        for x in range(cw):
            a = arow[x]
            c0 = brow[4 * x]
            c1 = brow[4 * x + 1]
            c2 = brow[4 * x + 2]
            if rich:
                rim = min(max(a - srow[x], zero), one) * a * f(0.6)
                c0 = c0 + rim
                c1 = c1 + rim * f(0.82)
                c2 = c2 + rim * f(0.95)
            s2 = shrow[x] * f(0.28)
            o = olrow[x] * f(1.0 / 65535.0)
            ia = one - a
            v = frow[3 * x]
            v = v + (k0 - v) * s2
            v = v + (one - v) * o
            frow[3 * x] = v * ia + c0
            v = frow[3 * x + 1]
            v = v + (k1 - v) * s2
            v = v + (one - v) * o
            frow[3 * x + 1] = v * ia + c1
            v = frow[3 * x + 2]
            v = v + (k2 - v) * s2
            v = v + (one - v) * o
            frow[3 * x + 2] = v * ia + c2
            if rich:
                crow[3 * x] = min(max(c0, zero), one)
                crow[3 * x + 1] = min(max(c1, zero), one)
                crow[3 * x + 2] = min(max(c2, zero), one)
        if rich:
            _pair_rows(crh, y, crow)


@njit(cache=True, nogil=True, inline="always")
def _pair_rows(dst, y, row):
    """2x2 の平均(cv2.INTER_AREA の 1/2 縮小と同じ足し順 ((p00 + p01) + p10) + p11)を 1 行ずつ dst に書く"""
    w = dst.shape[1]
    d = dst[y >> 1].reshape(w * 3)
    if (y & 1) == 0:
        for X in range(w):
            for c in range(3):
                d[3 * X + c] = row[6 * X + c] + row[6 * X + 3 + c]
    else:
        for X in range(w):
            for c in range(3):
                d[3 * X + c] = ((d[3 * X + c] + row[6 * X + c]) + row[6 * X + 3 + c]) * np.float32(0.25)


@njit(cache=True, nogil=True, inline="always")
def _lin2(i, n):
    """2 倍に拡大する cv2.INTER_LINEAR の、出力 i に対する元の 2 点と重み(端は 1 点)"""
    if (i & 1) == 0:
        s = (i >> 1) - 1
        if s < 0:
            return 0, 0, np.float32(1.0), np.float32(0.0)
        return s, s + 1, np.float32(0.25), np.float32(0.75)
    s = i >> 1
    if s >= n - 1:
        return n - 1, n - 1, np.float32(1.0), np.float32(0.0)
    return s, s + 1, np.float32(0.75), np.float32(0.25)


@njit(cache=True, nogil=True)
def _up2h(src):
    """(h, w, 3) を横だけ 2 倍に(cv2.INTER_LINEAR の横の段: 重み 0.25/0.75、両端は端の値)。各行を 1 次元(2w*3)で返す"""
    f = np.float32
    hh, hw = src.shape[0], src.shape[1]
    out = np.empty((hh, hw * 6), np.float32)
    for r in range(hh):
        s = src[r].reshape(hw * 3)
        o = out[r]
        for c in range(3):
            o[c] = s[c] * f(1.0) + s[c] * f(0.0)
            o[6 * hw - 3 + c] = s[3 * hw - 3 + c] * f(1.0) + s[3 * hw - 3 + c] * f(0.0)
        for X in range(1, hw):                      # 出力 2X: 0.25 * s[X-1] + 0.75 * s[X]
            for c in range(3):
                o[6 * X + c] = s[3 * X - 3 + c] * f(0.25) + s[3 * X + c] * f(0.75)
        for X in range(hw - 1):                     # 出力 2X+1: 0.75 * s[X] + 0.25 * s[X+1]
            for c in range(3):
                o[6 * X + 3 + c] = s[3 * X + c] * f(0.75) + s[3 * X + 3 + c] * f(0.25)
    return out


@njit(cache=True, nogil=True)
def _bloom_dh(buf, oy, ox, A, A0, crb, dh):
    """明るい細部 det = clip(clip(キャラ色) - 拡大(crb) - 0.04, 0, 1) * A を、2x2 の平均で dh(半分の大きさ)に書く"""
    f = np.float32
    one = f(1.0)
    zero = f(0.0)
    hh = crb.shape[0]
    ch, cw = A.shape[0], A.shape[1]
    HB = _up2h(crb)
    drow = np.zeros(cw * 3, np.float32)
    srow = np.zeros(cw, np.float32)
    for y in range(ch):
        r0, r1, b0, b1 = _lin2(y, hh)
        h0 = HB[r0]
        h1 = HB[r1]
        brow = buf[oy + y, ox:ox + cw].reshape(cw * 4)
        arow = A[y]
        if y >= 8:
            srow[:cw - 9] = A0[y - 8, 9:]
        for x in range(cw):
            a = arow[x]
            rim = min(max(a - srow[x], zero), one) * a * f(0.6)
            c0 = min(max(brow[4 * x] + rim, zero), one)
            c1 = min(max(brow[4 * x + 1] + rim * f(0.82), zero), one)
            c2 = min(max(brow[4 * x + 2] + rim * f(0.95), zero), one)
            lo = h0[3 * x] * b0 + h1[3 * x] * b1
            drow[3 * x] = min(max(c0 - lo - f(0.04), zero), one) * a
            lo = h0[3 * x + 1] * b0 + h1[3 * x + 1] * b1
            drow[3 * x + 1] = min(max(c1 - lo - f(0.04), zero), one) * a
            lo = h0[3 * x + 2] * b0 + h1[3 * x + 2] * b1
            drow[3 * x + 2] = min(max(c2 - lo - f(0.04), zero), one) * a
        _pair_rows(dh, y, drow)


@njit(cache=True, nogil=True)
def _add_up2(fr, oy, ox, bl):
    """fr[oy:, ox:] += bl を 2 倍に拡大したもの(cv2.INTER_LINEAR と同じく、横に広げてから縦)"""
    hh = bl.shape[0]
    HB = _up2h(bl)
    n = HB.shape[1]
    cw = n // 3
    for y in range(2 * hh):
        r0, r1, b0, b1 = _lin2(y, hh)
        h0 = HB[r0]
        h1 = HB[r1]
        frow = fr[oy + y, ox:ox + cw].reshape(n)
        for i in range(n):
            frow[i] = frow[i] + (h0[i] * b0 + h1[i] * b1)


@njit(cache=True, nogil=True, inline="always")
def _ap(M, x, y):
    return M[0, 0] * x + M[0, 1] * y + M[0, 2], M[1, 0] * x + M[1, 1] * y + M[1, 2]


@njit(cache=True, nogil=True, inline="always")
def _fpz(x, y, wp):
    """顔の奥行き(render.py の fp_z と同じ式): 球に、あごの角で小さくなる係数を掛ける。
    wp = cx, cy, rx, ry, ax, ay, 2, c, y0, y1, w。返り値: z と、z の x・y での傾き"""
    dx = x - wp[0]
    u = dx / wp[2]
    v = (y - wp[1]) / wp[3]
    r2 = 1 - u * u - v * v
    if r2 <= 1e-4:
        return 0.0, 0.0, 0.0
    zs = np.sqrt(r2)
    c = wp[7]
    w = wp[10]
    k = (y - wp[8]) / (wp[9] - wp[8])
    if k < 0.0:
        k = 0.0
    if k > 1.0:
        k = 1.0
    sm = k * k * (3 - 2 * k)
    dsm = 6 * k * (1 - k) / (wp[9] - wp[8])
    den = dx * dx + w * w
    tt = dx * dx / den
    dtt = 2 * dx * w * w / (den * den)
    m = 1 - c * sm * tt
    zx = -u / (wp[2] * zs) * m - zs * c * sm * dtt
    zy = -v / (wp[3] * zs) * m - zs * c * dsm * tt
    return zs * m, zx, zy


@njit(cache=True, nogil=True, inline="always")
def _winv(x, y, wp):
    """warp_fwd の逆(固定点反復 4 回)。render.py の warp_inv と同じ式"""
    if abs(wp[4]) + abs(wp[5]) < 1e-4:
        return x, y
    if wp.shape[0] > 9 and wp[6] > 1.5:
        # 顔の奥行きの面: x + ax z(x, y) = X, y + ay z(x, y) = Y。球の逆(式で解ける)からはじめて、ニュートン法 5 回
        ax = wp[4]
        ay = wp[5]
        a = ax / wp[2]
        b = ay / wp[3]
        up = (x - wp[0]) / wp[2]
        vp = (y - wp[1]) / wp[3]
        A = 1 + a * a + b * b
        B = a * up + b * vp
        D = B * B - A * (up * up + vp * vp - 1)
        z = 0.0
        if D >= 0:
            z = (B + np.sqrt(D)) / A
            if z < 0:
                z = 0.0
        sx = wp[0] + wp[2] * (up - a * z)
        sy = wp[1] + wp[3] * (vp - b * z)
        for _ in range(5):
            z, zx, zy = _fpz(sx, sy, wp)
            fx = sx + ax * z - x
            fy = sy + ay * z - y
            if abs(fx) + abs(fy) < 1e-6:     # あごの角から遠い所は球の逆がそのまま答え(1 回目で抜ける)
                break
            a11 = 1 + ax * zx
            a12 = ax * zy
            a21 = ay * zx
            a22 = 1 + ay * zy
            det = a11 * a22 - a12 * a21
            if det < 0.2:
                det = 0.2
            sx = sx - (a22 * fx - a12 * fy) / det
            sy = sy - (-a21 * fx + a11 * fy) / det
        return sx, sy
    if wp.shape[0] > 6 and wp[6] > 0.5:
        a = wp[4] / wp[2]
        b = wp[5] / wp[3]
        up = (x - wp[0]) / wp[2]
        vp = (y - wp[1]) / wp[3]
        A = 1 + a * a + b * b
        B = a * up + b * vp
        C = up * up + vp * vp - 1
        D = B * B - A * C
        z = 0.0
        if D >= 0:
            z = (B + np.sqrt(D)) / A
            if z < 0:
                z = 0.0
        return wp[0] + wp[2] * (up - a * z), wp[1] + wp[3] * (vp - b * z)
    sx = x
    sy = y
    for _ in range(4):
        u = (sx - wp[0]) / wp[2]
        v = (sy - wp[1]) / wp[3]
        f = 1 - u * u - v * v
        if f < 0:
            f = 0.0
        f = f * f
        sx = x - wp[4] * f
        sy = y - wp[5] * f
    return sx, sy


@njit(cache=True, nogil=True, inline="always")
def _sstep(e0, e1, x):
    t = (x - e0) / (e1 - e0)
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


@njit(cache=True, nogil=True)
def _ear_over(dst, x0, y0, w, h, Vi, Hi, wp, d0, d1, ex, ey, phi, img, o0, o1, ws):
    """イヤリング: 1 画素ずつ逆写像(頭の動き → ワープの逆 → 奥行き → 下のぶら下がり部分だけ振り子)を計算して重ねる。
    振り子の角度は境目(870..892)の外では一定なので、cos・sin はそこだけ毎回計算する"""
    one = np.float32(1.0)
    ca1 = np.cos(-phi)
    sa1 = np.sin(-phi)
    for yy in range(h):
        gy = float(y0 + yy)
        for xx in range(w):
            gx = float(x0 + xx)
            cx, cy = _ap(Vi, gx, gy)
            hx, hy = _ap(Hi, cx, cy)
            sx, sy = _winv(hx, hy, wp)
            sx = sx - d0
            sy = sy - d1
            dx = sx - ex
            dy = sy - ey
            if sy <= 870.0:                     # 振り子なし(角度 0)
                rx = ex + dx
                ry = ey + dy
            else:
                if sy >= 892.0:
                    ca, sa = ca1, sa1
                else:
                    a = -phi * _sstep(870.0, 892.0, sy)
                    ca = np.cos(a)
                    sa = np.sin(a)
                rx = ex + ca * dx - sa * dy
                ry = ey + sa * dx + ca * dy
            _px_over(dst, y0 + yy, x0 + xx, img, np.float32(rx * ws - o0), np.float32(ry * ws - o1), one, False, one)


@njit(cache=True, nogil=True)
def _lens_over(buf, x0, y0, w, h, gsx, gsy, lens, o0, o1, ws, c0x, c0y, c1x, c1y, kd):
    """レンズの映り込み: 4px 格子の逆写像を線形に広げ、レンズの形(lens)の中だけ光の帯を足す"""
    f = np.float32
    one = f(1.0)
    gh, gw = gsx.shape
    mid = (c0x + c1x) / 2
    for yy in range(h):
        j = yy >> 2
        fy = (yy & 3) * 0.25
        j0 = min(j, gh - 1)
        j1 = min(j + 1, gh - 1)
        for xx in range(w):
            i = xx >> 2
            fx = (xx & 3) * 0.25
            i0 = min(i, gw - 1)
            i1 = min(i + 1, gw - 1)
            sx = (gsx[j0, i0] * (1 - fx) + gsx[j0, i1] * fx) * (1 - fy) + (gsx[j1, i0] * (1 - fx) + gsx[j1, i1] * fx) * fy
            sy = (gsy[j0, i0] * (1 - fx) + gsy[j0, i1] * fx) * (1 - fy) + (gsy[j1, i0] * (1 - fx) + gsy[j1, i1] * fx) * fy
            mx = f(sx * ws - o0)
            my = f(sy * ws - o1)
            m = _bil2(lens, mx, my)
            if m == 0:
                continue
            if sx < mid:
                lx, ly = c0x, c0y
            else:
                lx, ly = c1x, c1y
            d = (sx - lx) * 0.62 + (sy - ly) * 0.78 + kd
            e1 = (d + 28) / 15
            e2 = (d - 16) / 5.5
            band = 0.85 * np.exp(-(e1 * e1)) + 0.6 * np.exp(-(e2 * e2))
            a = f(m * (0.015 + 0.26 * band))
            ia = one - a
            buf[y0 + yy, x0 + xx, 0] = buf[y0 + yy, x0 + xx, 0] * ia + a
            buf[y0 + yy, x0 + xx, 1] = buf[y0 + yy, x0 + xx, 1] * ia + a * f(0.97)
            buf[y0 + yy, x0 + xx, 2] = buf[y0 + yy, x0 + xx, 2] * ia + a


@njit(cache=True, nogil=True, inline="always")
def _bil2(src, mx, my):
    sh_, sw_ = src.shape[0], src.shape[1]
    x0 = np.int64(np.floor(mx))
    y0 = np.int64(np.floor(my))
    if x0 >= sw_ or x0 + 1 < 0 or y0 >= sh_ or y0 + 1 < 0:
        return np.float32(0.0)
    ax = mx - np.float32(x0)
    ay = my - np.float32(y0)
    bx = np.float32(1.0) - ax
    by = np.float32(1.0) - ay
    z = np.float32(0.0)
    p00 = src[y0, x0] if (0 <= x0 < sw_ and 0 <= y0 < sh_) else z
    p01 = src[y0, x0 + 1] if (0 <= x0 + 1 < sw_ and 0 <= y0 < sh_) else z
    p10 = src[y0 + 1, x0] if (0 <= x0 < sw_ and 0 <= y0 + 1 < sh_) else z
    p11 = src[y0 + 1, x0 + 1] if (0 <= x0 + 1 < sw_ and 0 <= y0 + 1 < sh_) else z
    return (p00 * bx + p01 * ax) * by + (p10 * bx + p11 * ax) * ay


# ---- 逆写像(画面の 4px 格子 → 元のキャンバス → 層の画素)。render.py の head_inv / hair_inv / body_inv /
#      neck_inv / body_shade と同じ式を float64 で計算し、層の画素座標を float32 で書く
@njit(cache=True, nogil=True)
def _gm_head(mx, my, x0, y0, step, Vi, Hi, wp, d0, d1, ws, o0, o1):
    gh, gw = mx.shape
    for j in range(gh):
        gy = y0 + step * j
        for i in range(gw):
            cx, cy = _ap(Vi, x0 + step * i, gy)
            hx, hy = _ap(Hi, cx, cy)
            sx, sy = _winv(hx, hy, wp)
            mx[j, i] = np.float32((sx - d0) * ws - o0)
            my[j, i] = np.float32((sy - d1) * ws - o1)


@njit(cache=True, nogil=True)
def _gm_hair(mx, my, x0, y0, step, Vi, Hi, wp, d0, d1, ws, o0, o1, bx, st, sg, root, tip, k, ph, swy, uni, dlt, C):
    """髪: 頭の逆写像のあと、束ごとの揺れ(ガウスでなめらかにつなぐ)と毛先のうねり。
    束が等間隔(uni)なら、ガウスの重みは g_b = g_(b-1) * exp(dlt * q0) * C[b-1] で exp 2 回にまとめる
    (dlt = 間隔 / sg、C[j] = exp(-0.5 * dlt^2 * (2j + 1))。直接計算との差は 1e-14 程度)。
    揺れの重み w が 0(根元より上)の点は、元の式でも座標がそのままなので計算を省く"""
    gh, gw = mx.shape
    nb = bx.shape[0]
    for j in range(gh):
        gy = y0 + step * j
        for i in range(gw):
            cx, cy = _ap(Vi, x0 + step * i, gy)
            hx, hy = _ap(Hi, cx, cy)
            sx, sy = _winv(hx, hy, wp)
            sx = sx - d0
            sy = sy - d1
            w = min(max((sy - root) / (tip - root), 0.0), 1.0)
            if w == 0.0:
                rx = sx
                ry = sy
            else:
                n1 = 0.0
                n2 = 0.0
                den = 0.0
                if uni:
                    q = (sx - bx[0]) / sg
                    g = np.exp(-0.5 * (q * q))
                    R = np.exp(dlt * q)
                    for b in range(nb):
                        if b > 0:
                            g = g * R * C[b - 1]
                        gg = g + 1e-6
                        n1 += gg * st[2 * b]
                        n2 += gg * st[2 * b + 1]
                        den += gg
                else:
                    for b in range(nb):
                        q = (sx - bx[b]) / sg
                        gg = np.exp(-0.5 * (q * q)) + 1e-6
                        n1 += gg * st[2 * b]
                        n2 += gg * st[2 * b + 1]
                        den += gg
                s1 = n1 / den
                s2 = n2 / den
                wave = 2.0 * np.sin(ph + sy / 90.0 + sx / 160.0)
                if w == 1.0:
                    w15 = 1.0
                    w3 = 1.0
                    w16 = 1.0
                else:
                    w15 = w * np.sqrt(w)
                    w3 = w * w * w
                    w16 = w ** 1.6
                rx = sx - k * (s1 * w15 + s2 * w3) - wave * w16
                ry = sy - swy * k * 0.6 * w16
            mx[j, i] = np.float32(rx * ws - o0)
            my[j, i] = np.float32(ry * ws - o1)


@njit(cache=True, nogil=True)
def _gm_neck(mx, my, x0, y0, step, Vi, Hi, wpf, Bi, wpb, ws, o0, o1):
    """顔の土台: 首の付け根(1060..1190)で頭の動きから体の動きへなめらかに切り替える"""
    gh, gw = mx.shape
    for j in range(gh):
        gy = y0 + step * j
        for i in range(gw):
            cx, cy = _ap(Vi, x0 + step * i, gy)
            ax, ay = _ap(Hi, cx, cy)
            hx, hy = _winv(ax, ay, wpf)
            ax, ay = _ap(Bi, cx, cy)
            bx, by = _winv(ax, ay, wpb)
            w = 1 - _sstep(1060.0, 1190.0, by)
            mx[j, i] = np.float32((w * hx + (1 - w) * bx) * ws - o0)
            my[j, i] = np.float32((w * hy + (1 - w) * by) * ws - o1)


@njit(cache=True, nogil=True)
def _gm_neck2(mx, my, x0, y0, step, Vi, Hi, wpf, Bi, wpb, follow, ya, yb, ws, o0, o1):
    """首(顔と別のパーツ): 下の端は体、上の端は頭の動きを follow だけ追う(render.py の neck_inv2 と同じ)"""
    gh, gw = mx.shape
    for j in range(gh):
        gy = y0 + step * j
        for i in range(gw):
            cx, cy = _ap(Vi, x0 + step * i, gy)
            ax, ay = _ap(Hi, cx, cy)
            hx, hy = _winv(ax, ay, wpf)
            ax, ay = _ap(Bi, cx, cy)
            bx, by = _winv(ax, ay, wpb)
            w = follow * (1 - _sstep(ya, yb, by))
            mx[j, i] = np.float32((w * hx + (1 - w) * bx) * ws - o0)
            my[j, i] = np.float32((w * hy + (1 - w) * by) * ws - o1)


@njit(cache=True, nogil=True)
def _gm_body(mx, my, shg, use_sh, x0, y0, step, Vi, Bi, wp, S, shr, ws, o0, o1):
    """体: 胸の揺れ(左右 2 つ、S の各行 = px py tx ty cos sin scx scy c2x c2y cx cy side e)、肩すくめ・呼吸。
    use_sh のときは胸の陰影の係数(body_shade)も shg に書く"""
    gh, gw = mx.shape
    n = S.shape[0]
    for j in range(gh):
        gy = y0 + step * j
        for i in range(gw):
            cx, cy = _ap(Vi, x0 + step * i, gy)
            ax, ay = _ap(Bi, cx, cy)
            sx, sy = _winv(ax, ay, wp)
            ox = 0.0
            oy = 0.0
            wsum = 0.0
            ox2 = 0.0
            oy2 = 0.0
            lo = _sstep(1400.0, 1520.0, sy)
            for k in range(n if lo > 0.0 else 0):          # lo = 0 なら揺れの重みはどれも 0
                px, py, tx, ty = S[k, 0], S[k, 1], S[k, 2], S[k, 3]
                c, s_ = S[k, 4], S[k, 5]
                ccx, ccy, side = S[k, 10], S[k, 11], S[k, 12]
                u = sx - px - tx
                v = sy - py - ty
                u, v = c * u - s_ * v, s_ * u + c * v
                u = u / S[k, 6]
                v = v / S[k, 7]
                dx = sx - ccx
                dy = sy - (ccy + 35)
                rx = 275.0 if dx * side > 0 else 225.0
                ry = 300.0 if dy < 0 else 205.0
                qx = dx / rx
                qy = dy / ry
                r = np.sqrt(qx * qx + qy * qy)
                w = (1 - _sstep(0.15, 1.0, r)) * lo
                ox += w * (px + u - sx)
                oy += w * (py + v - sy)
                wsum += w
                qx = (sx - ccx) / 160
                qy = (sy - ccy - 60) / 140
                r2 = np.sqrt(qx * qx + qy * qy)
                w2 = (1 - _sstep(0.1, 1.0, r2)) * lo
                ox2 -= w2 * S[k, 8]
                oy2 -= w2 * S[k, 9]
            nrm = max(1.0, wsum)
            if shr > 1e-3:
                qa = sx - 360
                qb = sy - 1330
                qc = sx - 1400
                g = np.exp(-(qa * qa + qb * qb) / 51200) + np.exp(-(qc * qc + qb * qb) / 51200)
                oy2 += 12 * shr * g
            fx = sx + ox / nrm + ox2
            fy = sy + oy / nrm + oy2
            mx[j, i] = np.float32(fx * ws - o0)
            my[j, i] = np.float32(fy * ws - o1)
            if use_sh:
                m = 1.0
                for k in range(n):
                    e = S[k, 13]
                    qx = (fx - S[k, 10]) / 90
                    qy = (fy - S[k, 11] + 70) / 90
                    gt = np.exp(-(qx * qx + qy * qy) / 2)
                    qx = (fx - S[k, 10]) / 150
                    qy = (fy - S[k, 11] - 125) / 45
                    gb = np.exp(-(qx * qx + qy * qy) / 2)
                    m += -0.8 * e * gt + 1.2 * e * gb
                shg[j, i] = np.float32(m)


@njit(cache=True, nogil=True)
def _grade(fr, VIG, LEAK, lk):
    """色の仕上げ: ゆるい S 字・彩度・影と明るいところの色・周辺減光・光漏れ。
    周辺減光は 1 - VIG * (0.14, 0.17, 0.11)、光漏れは LEAK * (1, 0.72, 0.78)(どちらも float32 で元と同じ値)"""
    f = np.float32
    one = f(1.0)
    n = VIG.size
    fr2 = fr.reshape(n * 3)
    vg_ = VIG.reshape(n)
    lk_ = LEAK.reshape(n)
    for p in range(n):
        q = 3 * p
        r = min(max(fr2[q], f(0.0)), one)
        g = min(max(fr2[q + 1], f(0.0)), one)
        b = min(max(fr2[q + 2], f(0.0)), one)
        r = r * ((r * f(-0.24) + f(0.36)) * r + f(0.88))
        g = g * ((g * f(-0.24) + f(0.36)) * g + f(0.88))
        b = b * ((b * f(-0.24) + f(0.36)) * b + f(0.88))
        l_ = r * f(0.3) + g * f(0.59) + b * f(0.11)
        r = r * f(1.08)
        g = g * f(1.08)
        b = b * f(1.08)
        l2 = l_ * l_
        d2 = one - l_
        d2 = d2 * d2
        l8 = l_ * f(0.08)
        r = r + (f(0.006) * d2 + f(0.006) * l2 - l8)
        g = g + (-l8)
        b = b + (f(0.014) * d2 - f(0.006) * l2 - l8)
        vg = vg_[p]
        r = r * (one - vg * f(0.14))
        g = g * (one - vg * f(0.17))
        b = b * (one - vg * f(0.11))
        lkv = lk_[p]
        fr2[q] = r + (one - r) * lkv * lk
        fr2[q + 1] = g + (one - g) * (lkv * f(0.72)) * lk
        fr2[q + 2] = b + (one - b) * (lkv * f(0.78)) * lk


@njit(cache=True, nogil=True)
def _finish(fr, gr, rich, fade, out):
    """粒子を足し、白からのフェード、0 未満を切って 8bit に(cv2.convertScaleAbs と同じ丸め)"""
    f = np.float32
    one = f(1.0)
    zero = f(0.0)
    n = fr.shape[0] * fr.shape[1]
    fr2 = fr.reshape(n * 3)
    o2 = out.reshape(n * 3)
    g2 = gr.reshape(gr.size)
    fd = fade > 0
    for p in range(n):
        g = g2[p] if rich else zero
        for c in range(3):
            v = fr2[3 * p + c]
            if rich:
                v = v + g
            if fd:
                v = v * (one - fade) + fade
            v = max(v, zero)
            u = min(np.rint(v * f(255.0)), f(255.0))
            o2[3 * p + c] = np.uint8(u)


def _nb_warm():
    """プロセスを分ける前に 1 回コンパイルしておく(fork したワーカーはそのまま使える)"""
    f = np.float32
    z4 = np.zeros((8, 8, 4), f)
    z3 = np.zeros((8, 8, 3), f)
    z2 = np.zeros((8, 8), f)
    h3 = np.zeros((4, 4, 3), f)
    g2 = np.zeros((3, 3), f)
    m3 = np.eye(3)
    _remap_over(z4, 0, 0, 6, 6, g2, g2, z4, g2, True, f(0.5), np.zeros((3, 3), np.int64), 8)
    _over_into(z4, 0, 0, z4, f(0.5))
    _over_into(z3, 0, 0, z4, f(0.5))
    _hair_over(z4, 0, 0, z4, z2)
    _bg_init(z3, np.zeros((8, 3), f), np.zeros((10, 10), f), 1, 1, np.zeros((8, 3), f))
    _char_bbox(z4)
    _char_alpha(z4, 0, 0, z2, np.zeros((8, 8), np.uint16))
    _up2h(h3)
    _post_char(z3, 0, 0, z4, z2, z2, z2, z2, np.zeros(3, f), True, h3)
    _bloom_dh(z4, 0, 0, z2, z2, h3, h3.copy())
    _add_up2(z3, 0, 0, h3)
    _ear_over(z4, 0, 0, 4, 4, m3, m3, np.array([0.0, 0, 1, 1, 0.5, 0.5]), 0.0, 0.0, 1.0, 1.0, 0.1, z4, 0.0, 0.0, 1.0)
    _lens_over(z4, 0, 0, 4, 4, np.zeros((3, 3)), np.zeros((3, 3)), z2, 0.0, 0.0, 1.0, 0.0, 0.0, 1.0, 1.0, 0.0)
    _grade(z3, z2, z2, f(0.1))
    g3 = np.zeros((3, 3), f)
    wp = np.array([0.0, 0, 1, 1, 0.5, 0.5])
    _gm_head(g3, g3, 0.0, 0.0, 4.0, m3, m3, wp, 0.0, 0.0, 1.0, 0.0, 0.0)
    _gm_hair(g3, g3, 0.0, 0.0, 4.0, m3, m3, wp, 0.0, 0.0, 1.0, 0.0, 0.0, np.zeros(2), np.zeros(4), 1.0, 0.0, 1.0, 1.0, 0.0, 0.0,
             True, 1.0, np.ones(1))
    _gm_neck(g3, g3, 0.0, 0.0, 4.0, m3, m3, wp, m3, wp, 1.0, 0.0, 0.0)
    _gm_body(g3, g3, g3, True, 0.0, 0.0, 4.0, m3, m3, wp, np.ones((2, 14)), 0.1, 1.0, 0.0, 0.0)
    _finish(z3, z2, True, f(0.0), np.zeros((8, 8, 3), np.uint8))


_nb_warm()
