export default {
  async fetch(request, env) {
    const origin = request.headers.get("Origin") || "";
    const allowedOrigin = env.ALLOWED_ORIGIN || "";
    const corsOrigin = origin === allowedOrigin ? origin : "null";
    const cors = {
      "Access-Control-Allow-Origin": corsOrigin,
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
      "Vary": "Origin"
    };

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: cors });
    }

    const url = new URL(request.url);

    if (url.pathname === "/command" && request.method === "POST") {
      if (!allowedOrigin || origin !== allowedOrigin) {
        return Response.json({ error: "Origin not allowed" }, { status: 403, headers: cors });
      }
      try {
        const body = await request.json();
        if (!env.DASHBOARD_PIN || body.pin !== env.DASHBOARD_PIN) {
          return Response.json({ error: "Invalid PIN" }, { status: 401, headers: cors });
        }

        const allowedCommands = new Set(["square_off", "pause", "resume"]);
        if (!allowedCommands.has(body.command)) {
          return Response.json({ error: "Invalid command" }, { status: 400, headers: cors });
        }

        // Keep only one pending command. Dashboard UI disables duplicate clicks while sending.
        const command = {
          id: crypto.randomUUID(),
          command: body.command,
          created_at: new Date().toISOString()
        };
        await env.CONTROL_KV.put("pending_command", JSON.stringify(command), {
          expirationTtl: 300
        });

        return Response.json(
          { success: true, command: body.command, id: command.id },
          { headers: cors }
        );
      } catch {
        return Response.json({ error: "Invalid request" }, { status: 400, headers: cors });
      }
    }

    if (url.pathname === "/bot/command" && request.method === "GET") {
      const auth = request.headers.get("Authorization") || "";
      if (!env.CONTROL_TOKEN || auth !== `Bearer ${env.CONTROL_TOKEN}`) {
        return Response.json({ error: "Unauthorized" }, { status: 401 });
      }

      const raw = await env.CONTROL_KV.get("pending_command");
      if (!raw) return Response.json({ command: null });

      // Keep the command until the bot confirms successful processing.
      return Response.json(JSON.parse(raw));
    }

    if (url.pathname === "/bot/ack" && request.method === "POST") {
      const auth = request.headers.get("Authorization") || "";
      if (!env.CONTROL_TOKEN || auth !== `Bearer ${env.CONTROL_TOKEN}`) {
        return Response.json({ error: "Unauthorized" }, { status: 401 });
      }
      try {
        const body = await request.json();
        const raw = await env.CONTROL_KV.get("pending_command");
        if (raw) {
          const pending = JSON.parse(raw);
          if (pending.id === body.id) {
            await env.CONTROL_KV.delete("pending_command");
          }
        }
        return Response.json({ success: true });
      } catch {
        return Response.json({ error: "Invalid acknowledgement" }, { status: 400 });
      }
    }

    return new Response("Not Found", { status: 404 });
  }
};
