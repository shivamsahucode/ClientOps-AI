// Run with the Node auto-instrumentation preload.
const express = require("express");
const http = require("node:http");
const app = express();
app.get("/checkout", (_, res) => res.sendStatus(503));
const server = app.listen(0, "127.0.0.1", () => {
  http.get("http://127.0.0.1:" + server.address().port + "/checkout", res => {
    res.resume();
    if (res.statusCode !== 503) process.exitCode = 1;
    server.close();
  });
});
