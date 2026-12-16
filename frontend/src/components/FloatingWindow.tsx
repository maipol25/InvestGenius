import React, { useEffect, useRef, useState } from "react";

export interface WindowRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

type ResizeDir = "n" | "s" | "e" | "w" | "ne" | "nw" | "se" | "sw";

interface FloatingWindowProps {
  initialRect: WindowRect;
  minWidth?: number;
  minHeight?: number;
  className?: string;
  zIndex?: number;
  onFocus?: () => void;
  renderHeader: (dragProps: { onPointerDown: (e: React.PointerEvent) => void }) => React.ReactNode;
  children: React.ReactNode;
}

export const FloatingWindow: React.FC<FloatingWindowProps> = ({
  initialRect,
  minWidth = 320,
  minHeight = 260,
  className = "",
  zIndex = 45,
  onFocus,
  renderHeader,
  children,
}) => {
  const [rect, setRect] = useState<WindowRect>(() => {
    const vw = typeof window !== "undefined" ? window.innerWidth : 1280;
    const vh = typeof window !== "undefined" ? window.innerHeight : 800;
    const w = Math.min(Math.max(initialRect.width, minWidth), Math.max(minWidth, vw - 24));
    const h = Math.min(Math.max(initialRect.height, minHeight), Math.max(minHeight, vh - 24));
    const x = Math.min(Math.max(12, initialRect.x), Math.max(12, vw - w - 12));
    const y = Math.min(Math.max(12, initialRect.y), Math.max(12, vh - h - 12));
    return { x, y, width: w, height: h };
  });

  const actionRef = useRef<
    | {
        mode: "drag";
        startX: number;
        startY: number;
        orig: WindowRect;
      }
    | {
        mode: "resize";
        dir: ResizeDir;
        startX: number;
        startY: number;
        orig: WindowRect;
      }
    | null
  >(null);

  useEffect(() => {
    const onPointerMove = (e: PointerEvent) => {
      const act = actionRef.current;
      if (!act) return;
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const dx = e.clientX - act.startX;
      const dy = e.clientY - act.startY;

      if (act.mode === "drag") {
        const nextX = Math.min(Math.max(8, act.orig.x + dx), Math.max(8, vw - act.orig.width - 8));
        const nextY = Math.min(Math.max(8, act.orig.y + dy), Math.max(8, vh - 48));
        setRect((prev) => ({ ...prev, x: nextX, y: nextY }));
        return;
      }

      let { x, y, width, height } = act.orig;
      const dir = act.dir;

      if (dir.includes("e")) {
        width = Math.min(Math.max(minWidth, act.orig.width + dx), vw - act.orig.x - 8);
      }
      if (dir.includes("s")) {
        height = Math.min(Math.max(minHeight, act.orig.height + dy), vh - act.orig.y - 8);
      }
      if (dir.includes("w")) {
        const maxLeft = act.orig.x + act.orig.width - minWidth;
        const nextX = Math.min(Math.max(8, act.orig.x + dx), maxLeft);
        width = act.orig.x + act.orig.width - nextX;
        x = nextX;
      }
      if (dir.includes("n")) {
        const maxTop = act.orig.y + act.orig.height - minHeight;
        const nextY = Math.min(Math.max(8, act.orig.y + dy), maxTop);
        height = act.orig.y + act.orig.height - nextY;
        y = nextY;
      }

      setRect({ x, y, width, height });
    };

    const onPointerUp = () => {
      if (actionRef.current) {
        actionRef.current = null;
        document.body.style.userSelect = "";
      }
    };

    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    return () => {
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
    };
  }, [minWidth, minHeight]);

  const startDrag = (e: React.PointerEvent) => {
    if ((e.target as HTMLElement).closest("button, input, a, select, textarea")) return;
    e.preventDefault();
    onFocus?.();
    document.body.style.userSelect = "none";
    actionRef.current = { mode: "drag", startX: e.clientX, startY: e.clientY, orig: rect };
  };

  const startResize = (dir: ResizeDir) => (e: React.PointerEvent) => {
    e.preventDefault();
    e.stopPropagation();
    onFocus?.();
    document.body.style.userSelect = "none";
    actionRef.current = { mode: "resize", dir, startX: e.clientX, startY: e.clientY, orig: rect };
  };

  return (
    <div
      onPointerDown={() => onFocus?.()}
      style={{
        left: `${rect.x}px`,
        top: `${rect.y}px`,
        width: `${rect.width}px`,
        height: `${rect.height}px`,
        zIndex,
      }}
      className={`fixed flex flex-col overflow-hidden rounded-2xl shadow-2xl ${className}`}
    >
      {/* Draggable Header */}
      {renderHeader({ onPointerDown: startDrag })}

      {/* Body */}
      {children}

      {/* Edge & Corner Resize Handles */}
      <div onPointerDown={startResize("n")} className="absolute left-3 right-3 top-0 h-1.5 cursor-ns-resize" />
      <div onPointerDown={startResize("s")} className="absolute bottom-0 left-3 right-3 h-1.5 cursor-ns-resize" />
      <div onPointerDown={startResize("w")} className="absolute bottom-3 left-0 top-3 w-1.5 cursor-ew-resize" />
      <div onPointerDown={startResize("e")} className="absolute bottom-3 right-0 top-3 w-1.5 cursor-ew-resize" />
      <div onPointerDown={startResize("nw")} className="absolute left-0 top-0 h-3 w-3 cursor-nwse-resize" />
      <div onPointerDown={startResize("ne")} className="absolute right-0 top-0 h-3 w-3 cursor-nesw-resize" />
      <div onPointerDown={startResize("sw")} className="absolute bottom-0 left-0 h-3 w-3 cursor-nesw-resize" />
      <div onPointerDown={startResize("se")} className="absolute bottom-0 right-0 h-3.5 w-3.5 cursor-nwse-resize" />
    </div>
  );
};
