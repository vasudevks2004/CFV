package ai.naadan.mobile;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import java.util.Locale;
import java.util.Random;
import java.util.UUID;
import org.junit.Test;

/** Bounded seeded properties: no network, Android runtime, or nondeterministic seed. */
public final class BridgePathPropertyTest {
    private static String uuid(Random random) {
        return new UUID(random.nextLong(), random.nextLong()).toString();
    }

    private static boolean canonicalUuid(String value) {
        try { return UUID.fromString(value).toString().equals(value); }
        catch (IllegalArgumentException error) { return false; }
    }

    // Segment-based reference grammar, independent from the production regexes.
    private static boolean grammar(String value) {
        if (value == null || value.length() > 256) return false;
        String[] parts = value.split("/", -1);
        if (parts.length < 3 || !parts[0].isEmpty() || !"v1".equals(parts[1])) return false;
        if (parts.length == 3) return java.util.Set.of("status", "preferences", "chat", "conversations", "sites").contains(parts[2]);
        if ("conversations".equals(parts[2])) {
            String id = parts[3];
            if (id.isEmpty() || id.length() > 18 || id.charAt(0) < '1' || id.charAt(0) > '9') return false;
            for (int i = 1; i < id.length(); i++) if (id.charAt(i) < '0' || id.charAt(i) > '9') return false;
            return parts.length == 4 || parts.length == 5 && "preferences".equals(parts[4]);
        }
        if (!canonicalUuid(parts[3])) return false;
        if ("jobs".equals(parts[2])) return parts.length == 4 || parts.length == 5 && "stop".equals(parts[4]);
        if ("site-jobs".equals(parts[2])) return parts.length == 4 || parts.length == 5 && "cancel".equals(parts[4]);
        if (!"sites".equals(parts[2])) return false;
        if (parts.length == 4) return true;
        if (parts.length == 5) return java.util.Set.of("revisions", "restore", "bundle", "export").contains(parts[4]);
        return parts.length == 7 && "versions".equals(parts[4]) && canonicalUuid(parts[5])
                && java.util.Set.of("bundle", "export").contains(parts[6]);
    }

    @Test
    public void generatedCanonicalPathsMatchIndependentGrammar() {
        Random random = new Random(0x5eedbeefL);
        for (int sample = 0; sample < 1200; sample++) {
            String id = uuid(random), version = uuid(random);
            long conversation = 1 + Math.floorMod(random.nextLong(), 999999999999999999L);
            for (String path : new String[]{"/v1/status", "/v1/chat", "/v1/preferences", "/v1/conversations/" + conversation,
                    "/v1/conversations/" + conversation + "/preferences", "/v1/jobs/" + id, "/v1/jobs/" + id + "/stop",
                    "/v1/sites/" + id, "/v1/sites/" + id + "/revisions", "/v1/sites/" + id + "/restore",
                    "/v1/sites/" + id + "/versions/" + version + "/bundle", "/v1/site-jobs/" + id + "/cancel"}) {
                assertTrue(path, BridgeClient.supportedPath(path));
                assertTrue(grammar(path));
            }
        }
    }

    @Test
    public void everyGeneratedPathRejectsUrlSyntaxControlsAndTraversalMutations() {
        Random random = new Random(0x7a11cafeL);
        for (int sample = 0; sample < 400; sample++) {
            String path = "/v1/sites/" + uuid(random) + "/versions/" + uuid(random) + "/export";
            for (String suffix : new String[]{"/", "/..", "?q=1", "#fragment", "\r", "\n", "\0", "%2f", "/%2e%2e"}) {
                assertFalse(BridgeClient.supportedPath(path + suffix));
                assertFalse(BridgeClient.supportedPath(suffix + path));
            }
            assertFalse(BridgeClient.supportedPath("https://192.168.1.20:8765" + path));
            assertFalse(BridgeClient.supportedPath("/v1/jobs/" + uuid(random).toUpperCase(Locale.ROOT)));
        }
    }

    @Test
    public void arbitraryUnicodeAndAsciiPathsAgreeWithIndependentGrammar() {
        Random random = new Random(0x13579aceL);
        String alphabet = "/v1statuspreferencesconversationsjobs-sites0123456789abcdef?%#.:\\\r\n\0";
        for (int sample = 0; sample < 6000; sample++) {
            StringBuilder candidate = new StringBuilder(random.nextBoolean() ? "/v1/" : "");
            int length = random.nextInt(280);
            for (int i = 0; i < length; i++) candidate.append(random.nextInt(10) == 0
                    ? (char) random.nextInt(0x10000) : alphabet.charAt(random.nextInt(alphabet.length())));
            String value = candidate.toString();
            assertEquals(grammar(value), BridgeClient.supportedPath(value));
        }
    }

    @Test
    public void oversizedAndAmbiguousIdentifierFamiliesAreRejected() {
        for (String id : new String[]{"0", "00", "01", "-1", "+1", "1".repeat(19), "1".repeat(100000), "١", "１"}) {
            assertFalse(BridgeClient.supportedPath("/v1/conversations/" + id));
        }
        for (String id : new String[]{"-".repeat(36), "a".repeat(36), "1-1-1-1-1", "a".repeat(100000)}) {
            assertFalse(BridgeClient.supportedPath("/v1/jobs/" + id));
        }
    }
}
