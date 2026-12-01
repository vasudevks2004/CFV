# Connect apps in naadan.ai

Open **Plugins** in the sidebar, choose an app, and use **Connection instructions** to open its official setup page. Enter the token in the password field and click **Connect & verify**. A connection is shown only after the provider accepts the request and returns a valid account or table response.

After connecting, click the app's load button to retrieve its supported data. Review the result and choose **Add to chat** to append it to your current draft. This preserves your question and does not send a message automatically. Your local model receives the data when you send that draft.

| App | Setup | Supported data |
| --- | --- | --- |
| GitHub | Personal access token with read access to the repositories you select | Up to 30 accessible repositories, sorted by recent updates |
| Notion | Internal integration token with Read content; share the desired pages with that integration | Search results for up to 30 shared pages (page metadata, not full page blocks) |
| Slack | Bot or user token with `channels:read` | Up to 30 public channels; no private channels, message history or message sending |
| Linear | Personal API key with Read permissions and access to the desired teams | Up to 30 assigned issues |
| Todoist | Personal API token from Settings → Integrations → Developer | Up to 30 active tasks |
| Supabase | Exact table REST URL, `sb_publishable_…` key and optional authenticated user's access token | Up to 30 rows visible through the table's grants and row-level security |

For Supabase, use an endpoint such as `https://your-project.supabase.co/rest/v1/your_table`, without a query string. The connector supplies the row limit. Secret keys, service-role tokens and arbitrary endpoints are refused. A successful empty response means the table endpoint was reachable; it does not establish that the account can see every row.

Credentials stay in memory by default. To retain a verified connection, select **Remember this connection securely on this Windows account** when connecting. The app saves those credentials with Windows DPAPI protection under its local app-data folder. After restarting, choose **Reconnect saved account** to unlock and re-verify them. No provider is contacted at startup or polled in the background.

**Disconnect** clears the app's registered credentials, loaded data and any saved credentials for that provider. Explicit **Quit** clears session credentials while retaining connections you chose to save. Closing the window to the tray keeps the current session running. No chat or memory is uploaded to these providers. Each verification, reconnect or load requires clicking its button, and the network indicator shows the active request.

The built-in connectors expose these read operations only. This version does not install executable third-party packages, offer an OAuth sign-in flow, or send/edit app content. API tokens are obtained through each provider's account settings; a Codex plugin connection is separate from a naadan.ai connection.

Provider failures, rate limits and revoked credentials are shown on the Plugins page. The global **Stop** button cancels an active request. Response size is limited to 2 MiB; at most 12,000 characters from a loaded response are attached to a chat draft, with a shortening notice when needed. Plugin responses are untrusted reference data and never dispatch tools automatically.
