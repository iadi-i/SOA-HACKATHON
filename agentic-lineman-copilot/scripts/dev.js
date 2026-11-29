const { spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const python = path.join(
  root,
  "backend",
  ".venv",
  process.platform === "win32" ? "Scripts" : "bin",
  process.platform === "win32" ? "python.exe" : "python",
);

if (!fs.existsSync(python)) {
  console.error("Backend virtual environment not found. Create it and install backend/requirements.txt first.");
  process.exit(1);
}

const port = process.env.PORT || "8000";
const env = {
  ...process.env,
  APP_ENV: "development",
  DATABASE_URL: "",
  SUPABASE_URL: "",
  SUPABASE_SERVICE_KEY: "",
  SUPABASE_BUCKET: "repair-photos",
  TELEGRAM_BOT_TOKEN: (process.env.LOCAL_TELEGRAM_BOT_TOKEN || "").trim(),
  REVIEWER_PIN: "1234",
};

console.log(`Starting frontend and backend at http://127.0.0.1:${port}`);
console.log("Using local SQLite; Supabase is disabled for this run.");
console.log(`Telegram polling is ${env.TELEGRAM_BOT_TOKEN ? "enabled" : "disabled"}.`);

const server = spawn(
  python,
  [
    "-m",
    "uvicorn",
    "app.main:app",
    "--app-dir",
    path.join(root, "backend"),
    "--reload",
    "--reload-dir",
    path.join(root, "backend", "app"),
    "--host",
    "127.0.0.1",
    "--port",
    port,
  ],
  { cwd: root, env, stdio: "inherit" },
);

server.on("error", (error) => {
  console.error(`Could not start the backend: ${error.message}`);
  process.exitCode = 1;
});

server.on("exit", (code, signal) => {
  process.exitCode = code ?? (signal ? 1 : 0);
});
