-- Retention for the tables the python starter made (0001_init, 0003_agents). Pixel Chennai has no sign-in
-- ([auth] provider = "none"), no MCP server ([mcp] server = "none") and no notes: no code writes to these tables, and
-- production holds no row in any of them. With nothing to delete, each is declared kept, so agc check and agent.cloud's
-- review (unbounded-table) stop naming it. Should a feature start writing one, give it a scheduled delete instead.
COMMENT ON TABLE users IS 'agc:kept: unused starter table; the map has no sign-in, so nothing writes here';
COMMENT ON TABLE sessions IS 'agc:kept: unused starter table; the map has no sign-in, so nothing writes here';
COMMENT ON TABLE notes IS 'agc:kept: unused starter table; the map has no notes, so nothing writes here';
COMMENT ON TABLE jobs IS 'agc:kept: unused starter table; nothing queues a job, so nothing writes here';
COMMENT ON TABLE mcp_grants IS 'agc:kept: unused starter table; the app has no MCP server, so nothing writes here';
COMMENT ON TABLE mcp_refresh IS 'agc:kept: unused starter table; the app has no MCP server, so nothing writes here';
COMMENT ON TABLE mcp_nonces IS 'agc:kept: unused starter table; the app has no MCP server, so nothing writes here';
COMMENT ON TABLE mcp_registrations IS 'agc:kept: unused starter table; the app has no MCP server, so nothing writes here';
COMMENT ON TABLE mcp_calls IS 'agc:kept: unused starter table; the app has no MCP server, so nothing writes here';
COMMENT ON TABLE mcp_approvals IS 'agc:kept: unused starter table; the app has no MCP server, so nothing writes here';
COMMENT ON TABLE mcp_blocked IS 'agc:kept: unused starter table; the app has no MCP server, so nothing writes here';
COMMENT ON TABLE mcp_points IS 'agc:kept: unused starter table; the app has no MCP server, so nothing writes here';
