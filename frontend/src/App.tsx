import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import {
  BayesianPage,
  CupedPage,
  DecisionPage,
  FrequentistPage,
  ImpactPage,
  SegmentsPage,
  SequentialPage,
} from "./pages/AnalysisPages";
import { Designer } from "./pages/Designer";
import { BenchmarksPage, HistoryPage, MethodologyPage, SettingsPage } from "./pages/MiscPages";
import { Overview } from "./pages/Overview";
import { Quality } from "./pages/Quality";
import { Upload } from "./pages/Upload";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<Overview />} />
        <Route path="/designer" element={<Designer />} />
        <Route path="/upload" element={<Upload />} />
        <Route path="/quality" element={<Quality />} />
        <Route path="/frequentist" element={<FrequentistPage />} />
        <Route path="/bayesian" element={<BayesianPage />} />
        <Route path="/cuped" element={<CupedPage />} />
        <Route path="/sequential" element={<SequentialPage />} />
        <Route path="/segments" element={<SegmentsPage />} />
        <Route path="/impact" element={<ImpactPage />} />
        <Route path="/decision" element={<DecisionPage />} />
        <Route path="/history" element={<HistoryPage />} />
        <Route path="/methodology" element={<MethodologyPage />} />
        <Route path="/benchmarks" element={<BenchmarksPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
