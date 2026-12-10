import type { Metadata, Viewport } from "next";
import { StudyApp } from "@/components/study/StudyApp";

export const metadata: Metadata = {
  title: "Study · DualSight",
  description: "Your private study library: ask your own notes, get cited answers, review flashcards.",
  manifest: "/study.webmanifest",
  robots: { index: false, follow: false },
  appleWebApp: { capable: true, title: "Study", statusBarStyle: "default" },
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, viewportFit: "cover" };

export default function StudyPage() {
  return <StudyApp />;
}
