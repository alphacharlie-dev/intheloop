import { spawnSync } from "node:child_process";

const SKIP_TOOLS = new Set(["question", "todowrite", "todoread", "webfetch", "websearch", "skill"]);

export default {
  id: "intheloop-gate",
  async setup(ctx) {
    await ctx.tool.hook("execute.before", (event) => {
      const tool = String(event?.tool || "");
      if (!tool || SKIP_TOOLS.has(tool.toLowerCase())) {
        return;
      }
      const cwd = event?.cwd || ctx?.location?.directory || process.cwd();
      const args = event?.input ?? event?.args ?? {};
      const payload = JSON.stringify({ tool, args, cwd });
      const res = spawnSync("intheloop", ["gate", "--harness", "opencode"], {
        input: payload,
        encoding: "utf8",
        timeout: 15000,
      });
      if (res.error) {
        throw new Error(
          `intheloop gate: cannot run intheloop (${res.error.message}); run intheloop check`
        );
      }
      if (res.status !== 0) {
        const msg = (res.stderr || res.stdout || "").trim();
        throw new Error(msg || "intheloop gate: tool call refused");
      }
    });
  },
};
