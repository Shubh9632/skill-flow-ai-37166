# 💼 SKILL2JOB-AI — Skill-to-Career Path Recommendation System

**SKILL2JOB-AI** is a smart, AI-driven web application that helps students discover their ideal career roles, analyze skill gaps, and find real-time job/internship opportunities — all based on their personal skill set.

Developed and enhanced in **VS Code**, this project connects **student skills → roles → job openings** with a personalized dashboard.

---

## 🚀 Features

### 👤 User Authentication

* Secure **login/signup** with modern UI (glassmorphic dark theme).
* Supports social login (Google, GitHub – placeholder ready).

### 🧠 Skill Analyzer

* Users can **enter their own skills** using interactive chips.
* “**Analyze My Skills**” dynamically generates:

  * **Role compatibility** (e.g., Frontend Developer, Data Analyst).
  * **Skill gap analysis** showing missing or recommended skills.
  * **Radar/Bar charts** visualizing skill strength.

### 💼 Job Opportunities

* Displays **real-time job and internship cards** with:

  * Title, company, location, salary, date, and skill tags.
* **Apply Now** opens a built-in **Application Form** with:

  * Name, email, resume upload, and message.
* Confirms submission with toast notifications.

### 💬 AI Career Insight

* Smart suggestions like:
  *“You’re 75% ready for Frontend roles. Learn TypeScript to reach 90% compatibility.”*

### 📊 Dashboard Overview

* Skill input panel
* Role compatibility cards
* Skill gap visualization
* Job listing section
* Profile menu (save profile, sign out)

---

## 🛠️ Tech Stack

| Category               | Tools / Technologies               |
| ---------------------- | ---------------------------------- |
| **Frontend Framework** | React                               |
| **Styling**            | Tailwind CSS / ShadCN / Custom CSS |
| **Charting**           | Recharts (Radar / Bar charts)      |
| **Build Tool**         | Vite                               |
| **Version Control**    | Git & GitHub                       |
| **Editor**             | Visual Studio Code                 |
| **Design Tool**        | Custom Design                      |

---

## ⚙️ Installation & Setup (Run Locally)

1. **Clone the repository**

   ```bash
   git clone https://github.com/YourUsername/skill2job-ai.git
   cd skill2job-ai
   ```

2. **Install dependencies**

   ```bash
   npm install
   ```

3. **Run the development server**

   ```bash
   npm run dev
   ```

4. **Open in browser**

   ```
   http://localhost:5173
   ```

---

## 🧩 Project Structure

```
skill2job-ai/
├── public/
│   ├── assets/
│   └── favicon.ico
├── src/
│   ├── components/
│   ├── pages/
│   │   ├── Login.jsx
│   │   ├── Dashboard.jsx
│   │   ├── SkillAnalyzer.jsx
│   │   └── Jobs.jsx
│   ├── data/
│   ├── App.jsx
│   ├── main.jsx
│   └── styles/
├── README.md
└── package.json
```

---

## 💡 Future Enhancements

* Integrate **AI Resume Parser** → auto-extract skills from uploaded resume.
* Add backend using **Flask / Node.js** for storing user data.
* Connect live APIs (LinkedIn, Internshala, Indeed) for job listings.
* Add personalized **learning path recommendations**.

---

## 📸 Preview

*(Attach screenshot of your dashboard here)*

---

## 🤝 Contributors

**Developer:** Shubham Vaskar
**Tooling:** GitHub, VS Code
**Institution:** New Horizon College of Engineering
**Branch:** Computer Science (Lateral Entry)

---

## 🪄 License

This project is licensed under the **MIT License** — feel free to modify and build upon it.

---

## 💬 Acknowledgements

* Designed and prototyped with modern web technologies
* Icons from **Lucide React**
* Charts by **Recharts**
* Font: **Inter / Montserrat**
