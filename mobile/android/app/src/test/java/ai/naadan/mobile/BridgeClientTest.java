package ai.naadan.mobile;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

/** No sockets are opened: validate the existing bounded phone API path allowlist. */
public final class BridgeClientTest {
    private static final String ID = "08c4e7c2-1a1d-49c1-9770-746d5262b5c5";

    @Test
    public void chatAndStatusPathsAreAccepted() {
        for (String path : new String[]{"/v1/status", "/v1/preferences", "/v1/chat", "/v1/conversations",
                "/v1/conversations/1", "/v1/conversations/1/preferences", "/v1/jobs/" + ID,
                "/v1/jobs/" + ID + "/stop"}) {
            assertTrue(path, BridgeClient.supportedPath(path));
        }
    }

    @Test
    public void canonicalWebsitePathsAreAccepted() {
        for (String path : new String[]{"/v1/sites", "/v1/sites/" + ID, "/v1/sites/" + ID + "/revisions",
                "/v1/sites/" + ID + "/restore", "/v1/sites/" + ID + "/bundle",
                "/v1/sites/" + ID + "/versions/" + ID + "/export", "/v1/site-jobs/" + ID + "/cancel"}) {
            assertTrue(path, BridgeClient.supportedPath(path));
        }
    }

    @Test
    public void pathsCannotEscapeIntoToolsOrAnotherOrigin() {
        for (String path : new String[]{"/v1/tools", "/v1/models", "https://example.com/v1/status",
                "//example.com/v1/status", "/v1/sites/../private", "/v1/status?token=fixture",
                "/v1/status#fragment", "/v1/status/", "/v1/conversations/0", "/v1/conversations/-1"}) {
            assertFalse(path, BridgeClient.supportedPath(path));
        }
    }

    @Test
    public void invalidWebsiteIdentifiersAreRejected() {
        assertFalse(BridgeClient.supportedPath("/v1/sites/" + ID.toUpperCase(java.util.Locale.ROOT)));
        assertFalse(BridgeClient.supportedPath("/v1/sites/1-1-1-1-1"));
        assertFalse(BridgeClient.supportedPath(null));
    }
}
