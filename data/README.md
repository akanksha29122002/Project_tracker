# Real data drop folder

Place your **actual** student data files here. Nothing in this folder is fake or
seeded — the app only imports what you put here (or upload via the Import page).

## 1. Student master data
- File name: **`students.csv`** (or `.xlsx`) in this folder: `D:\project tracker\data\students.csv`
- Required/recognized columns (header row, case/format flexible):

| Column | Required | Notes |
|--------|----------|-------|
| `student_email` | **Yes** | primary identity key (must be a valid email) |
| `mentor_email` | recommended | |
| `university` | recommended | |
| `project_url` | recommended | GitHub repo URL for project analysis |
| `project_name` | recommended | |
| `track` | optional | defaults to `Track A` |
| `deadline` | optional | free text, e.g. `11:59 pm, 21 Aug 26` |

`students_template.csv` in this folder has the exact header row to copy.

## 2. Submission (video transcript) sheet — import LATER
- File name: **`submissions.csv`** (or `.xlsx`) here: `D:\project tracker\data\submissions.csv`
- Recognized columns: `Timestamp`, `Email address`, `Q1` … `Q10`
  (empty question cells are allowed — students submit across multiple days).

## How import works
- Idempotent: re-uploading the same file never creates duplicates.
- Rows without a valid email are reported as **unmatched** for review.
- Import either by uploading on the **Import** page (http://localhost:5173 → Import),
  or tell me the file is in place and I'll import it via the API.
