"use client";

import dynamic from "next/dynamic";

/** Rendered only in the browser, so no input is usable before React controls it. */
const Terminal = dynamic(() => import("@/components/Terminal").then((module) => module.Terminal), { ssr: false });

export default function Home() {
  return <Terminal />;
}
