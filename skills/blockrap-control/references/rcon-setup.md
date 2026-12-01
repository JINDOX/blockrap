# Set up RCON for a Java Edition server (once)

RCON is the server's remote console. Anyone who can reach the port and knows the password can run **any** server command, including `op` and `stop`. Treat the password like a key to the machine.

## 1. Turn it on

Stop the server, open `server.properties` in the server folder and set:

```
enable-rcon=true
rcon.port=25575
rcon.password=PUT-A-LONG-RANDOM-PASSWORD-HERE
broadcast-rcon-to-ops=false
```

- Make the password at least 20 random characters and never reuse one from anywhere else. A password manager's generator is ideal.
- Do not put `server.properties` in a repository, a chat or a screenshot.
- `broadcast-rcon-to-ops=false` stops every command from being echoed to all operators in chat while a build runs.

Start the server again.

## 2. Keep the port closed to the world

- On a home network do **not** forward port 25575 on the router.
- On a rented machine, block 25575 in the firewall except from `127.0.0.1`.
- Need to reach a server on another machine? Use an SSH tunnel and connect to `127.0.0.1`:
  `ssh -L 25575:127.0.0.1:25575 you@your-server`

## 3. Give the password to blockrap safely

The tool reads the password from the environment variable `BLOCKRAP_RCON_PASSWORD`, or asks for it with a hidden prompt when run in a normal terminal. It never accepts it as a command-line argument, because arguments show up in process lists and shell history.

- Simplest: run `blockrap send ... --yes` in your own terminal and type the password when asked (nothing is displayed).
- If an AI assistant runs the command for you, set the variable in your terminal **before** you start the assistant, so the password never appears in the conversation. In a Unix shell: `read -s BLOCKRAP_RCON_PASSWORD; export BLOCKRAP_RCON_PASSWORD`.

## 4. First connection

1. Make a tiny blueprint (a 3 x 3 floor) and run the dry run: `blockrap send tiny.json --origin X Y Z`. Nothing connects yet.
2. Run it with `--yes` near the origin. You should see `Done: 1 ok`.
3. A `login failed` message means the password does not match `rcon.password`. A `cannot connect` message means RCON is off, the port is different, or the server is not running.

## 5. When you are done

Change the password (or switch `enable-rcon` back to `false`) if you shared it or typed it somewhere you should not have.
