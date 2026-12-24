"use client";

import { useEffect, useRef } from "react";

/* ═══════════════════════════════════════════ */
/*  首页：浅色星空互动页                        */
/*  - 星空粒子（白/淡蓝/淡粉）漂移闪烁           */
/*  - 鼠标经过：光晕跟随 + 粒子被轻轻拨开        */
/*  - 点击：绽放一圈彩色花火                     */
/* ═══════════════════════════════════════════ */

const COLORS = ["#ffffff", "#dbeafe", "#fce7f3", "#bfdbfe", "#fbcfe8", "#e0e7ff"];

export default function Home() {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let raf = 0;
    let W = 0;
    let H = 0;
    const DPR = Math.min(2, window.devicePixelRatio || 1);

    const resize = () => {
      W = canvas.offsetWidth;
      H = canvas.offsetHeight;
      canvas.width = W * DPR;
      canvas.height = H * DPR;
      ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    };
    resize();
    window.addEventListener("resize", resize);

    /* 星空粒子 */
    const parts = Array.from({ length: 130 }, () => ({
      x: Math.random() * W,
      y: Math.random() * H,
      r: Math.random() * 2 + 0.6,
      vx: (Math.random() - 0.5) * 0.35,
      vy: (Math.random() - 0.5) * 0.35,
      tw: Math.random() * Math.PI * 2,
      tws: Math.random() * 0.03 + 0.01,
      spin: Math.random() < 0.5 ? 1 : -1, // 漩涡旋转方向
      c: COLORS[(Math.random() * COLORS.length) | 0],
    }));

    /* 鼠标 */
    const mouse = { x: -9999, y: -9999 };
    const onMove = (e: MouseEvent) => {
      mouse.x = e.clientX;
      mouse.y = e.clientY;
    };
    window.addEventListener("mousemove", onMove);

    /* 点击爆花 */
    type Burst = {
      pts: { x: number; y: number; vx: number; vy: number; r: number; life: number; c: string }[];
    };
    const bursts: Burst[] = [];
    const onDown = (e: MouseEvent) => {
      const x = e.clientX;
      const y = e.clientY;
      const n = 26;
      bursts.push({
        pts: Array.from({ length: n }, (_, i) => {
          const a = (i / n) * Math.PI * 2;
          const sp = Math.random() * 3 + 1.2;
          return {
            x, y,
            vx: Math.cos(a) * sp,
            vy: Math.sin(a) * sp - 0.6,
            r: Math.random() * 2.4 + 1,
            life: 1,
            c: COLORS[(Math.random() * COLORS.length) | 0],
          };
        }),
      });
      if (bursts.length > 10) bursts.shift();
    };
    window.addEventListener("mousedown", onDown);

    const tick = () => {
      ctx.clearRect(0, 0, W, H);

      /* 粒子 + 鼠标漩涡（切向旋转 + 轻微吸入） */
      for (const p of parts) {
        const dx = p.x - mouse.x;
        const dy = p.y - mouse.y;
        const d2 = dx * dx + dy * dy;
        if (d2 < 130 * 130 && d2 > 1) {
          const d = Math.sqrt(d2);
          const s = (130 - d) / 130; // 越靠近鼠标越强
          const tx = (-dy / d) * p.spin;
          const ty = (dx / d) * p.spin;
          p.x += tx * s * 1.7;
          p.y += ty * s * 1.7;
          p.x -= (dx / d) * s * 0.25; // 轻微吸入中心
          p.y -= (dy / d) * s * 0.25;
        }
        p.x += p.vx;
        p.y += p.vy;
        if (p.x < -10) p.x = W + 10;
        else if (p.x > W + 10) p.x = -10;
        if (p.y < -10) p.y = H + 10;
        else if (p.y > H + 10) p.y = -10;
        p.tw += p.tws;
        ctx.globalAlpha = 0.3 + 0.6 * Math.abs(Math.sin(p.tw));
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
        ctx.fillStyle = p.c;
        ctx.fill();
      }

      /* 鼠标光晕 */
      if (mouse.x > -100) {
        const g = ctx.createRadialGradient(mouse.x, mouse.y, 0, mouse.x, mouse.y, 150);
        g.addColorStop(0, "rgba(147,197,253,0.20)");
        g.addColorStop(0.5, "rgba(251,207,232,0.10)");
        g.addColorStop(1, "rgba(147,197,253,0)");
        ctx.globalAlpha = 1;
        ctx.fillStyle = g;
        ctx.fillRect(mouse.x - 150, mouse.y - 150, 300, 300);
      }

      /* 花火 */
      for (let i = bursts.length - 1; i >= 0; i--) {
        const b = bursts[i];
        let alive = false;
        for (const pt of b.pts) {
          pt.x += pt.vx;
          pt.y += pt.vy;
          pt.vy += 0.02;
          pt.life -= 0.018;
          if (pt.life > 0) {
            alive = true;
            ctx.globalAlpha = pt.life;
            ctx.beginPath();
            ctx.arc(pt.x, pt.y, pt.r * pt.life + 0.3, 0, Math.PI * 2);
            ctx.fillStyle = pt.c;
            ctx.fill();
          }
        }
        if (!alive) bursts.splice(i, 1);
      }
      ctx.globalAlpha = 1;
      raf = requestAnimationFrame(tick);
    };
    tick();

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mousedown", onDown);
    };
  }, []);

  return (
    <div className="relative -mx-6 -mt-4 overflow-hidden min-h-[calc(100vh-57px)] flex flex-col items-center justify-center bg-gradient-to-br from-[#fdfeff] via-[#f4f8ff] to-[#fdf2f7]">
      {/* 光斑 */}
      <div className="absolute -top-32 -left-32 w-[560px] h-[560px] rounded-full bg-sky-200/60 blur-[130px] animate-pulse-slow" />
      <div className="absolute top-1/3 -right-32 w-[480px] h-[480px] rounded-full bg-pink-200/60 blur-[130px] animate-pulse-slow" style={{ animationDelay: "1.3s" }} />
      <div className="absolute -bottom-32 left-1/3 w-[460px] h-[460px] rounded-full bg-indigo-200/50 blur-[120px] animate-pulse-slow" style={{ animationDelay: "2.2s" }} />
      <div className="absolute inset-0 home-grid" />
      <canvas ref={canvasRef} className="absolute inset-0 w-full h-full cursor-crosshair" />

      {/* 中央内容 */}
      <div className="relative text-center space-y-5 fade-in">
        <div className="home-float text-6xl drop-shadow-lg">🕊️</div>
        <h1 className="text-6xl font-black tracking-tight bg-gradient-to-r from-sky-400 via-indigo-400 to-pink-400 bg-clip-text text-transparent">
          Dovish
        </h1>
        <p className="text-sm tracking-[0.4em] text-slate-400">量 化 分 析 系 统</p>
        {/* 浮动彩点 */}
        <div className="flex items-center justify-center gap-3 pt-2">
          <span className="home-float w-2 h-2 rounded-full bg-sky-300" />
          <span className="home-float w-2 h-2 rounded-full bg-pink-300" style={{ animationDelay: "0.5s" }} />
          <span className="home-float w-2 h-2 rounded-full bg-indigo-300" style={{ animationDelay: "1s" }} />
          <span className="home-float w-2 h-2 rounded-full bg-sky-300" style={{ animationDelay: "1.5s" }} />
          <span className="home-float w-2 h-2 rounded-full bg-pink-300" style={{ animationDelay: "2s" }} />
        </div>
        <p className="text-xs text-slate-400/80 pt-3">
          ✨ 移动鼠标搅动星尘 · 点击绽放花火
        </p>
      </div>

      {/* 底部透视跑马灯（3D 倾斜无限滚动，纯装饰） */}
      <div className="absolute bottom-10 inset-x-0 home-marquee pointer-events-none">
        <div className="home-marquee-track">
          {[0, 1].map((dup) => (
            <div key={dup} className="flex shrink-0 items-center gap-12 pr-12 text-2xl">
              {["✦", "♥", "✧", "★", "✿", "◇", "☾", "✧", "★", "✿", "♥", "✦"].map((s, i) => (
                <span key={`${dup}-${i}`} className={i % 2 ? "text-pink-300/80" : "text-sky-300/80"}>
                  {s}
                </span>
              ))}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
