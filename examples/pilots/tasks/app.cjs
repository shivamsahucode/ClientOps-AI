const express = require("express");
const app = express();
const SESSION_SECONDS = 30;

// A local fixture session with a deterministic clock. No external accounts.
app.get("/tasks", (req, res) => {
  const age = Number(req.query.age);
  if (!Number.isInteger(age) || age < 0) return res.sendStatus(400);
  const expired = age >= SESSION_SECONDS;
  res.status(expired ? 401 : 200).json({
    session_seconds: SESSION_SECONDS,
    tasks: expired ? [] : ["Prepare shipment"],
  });
});
app.listen(Number(process.argv[2]), "127.0.0.1");
