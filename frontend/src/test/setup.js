import "@testing-library/jest-dom/vitest";
// Recharts' ResponsiveContainer needs ResizeObserver in jsdom.
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
