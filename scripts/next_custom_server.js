const http = require("http");
const path = require("path");

const appRoot = process.env.APP_ROOT || path.resolve(__dirname, "..");
const runtimeDir = process.env.FRONTEND_RUNTIME_DIR || path.join(appRoot, "frontend_runtime");
const nextPackageRoot = process.env.NEXT_PACKAGE_ROOT || path.join(runtimeDir, "node_modules", "next");
const hostname = process.env.FRONTEND_HOST || process.env.HOSTNAME || "0.0.0.0";
const port = Number(process.env.FRONTEND_PORT || process.env.PORT || 3001);

const next = require(nextPackageRoot);
const app = next({ dev: false, dir: appRoot, hostname, port });
const handle = app.getRequestHandler();

app.prepare().then(() => {
  http
    .createServer((req, res) => {
      handle(req, res);
    })
    .listen(port, hostname, () => {
      console.log(`frontend ready on http://${hostname}:${port}`);
    });
});
