import { NavLink, Route, Routes } from "react-router-dom";
import Dashboard from "./pages/Dashboard";
import Students from "./pages/Students";
import StudentDetail from "./pages/StudentDetail";
import ImportPage from "./pages/Import";
import Questions from "./pages/Questions";

export default function App() {
  return (
    <div className="layout">
      <aside className="sidebar">
        <h1>Assessment Tracker</h1>
        <nav>
          <NavLink to="/" end>Dashboard</NavLink>
          <NavLink to="/students">Students</NavLink>
          <NavLink to="/import">Import</NavLink>
          <NavLink to="/questions">Questions &amp; Rubric</NavLink>
        </nav>
      </aside>
      <main className="main">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/students" element={<Students />} />
          <Route path="/students/:id" element={<StudentDetail />} />
          <Route path="/import" element={<ImportPage />} />
          <Route path="/questions" element={<Questions />} />
        </Routes>
      </main>
    </div>
  );
}
