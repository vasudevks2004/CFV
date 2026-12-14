package ai.naadan.mobile;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

/** JVM regression tests for the existing cache-key boundary; no Android services. */
public final class SiteBundleTest {
    @Test
    public void canonicalUuidIsAccepted() {
        assertTrue(SiteBundle.uuid("08c4e7c2-1a1d-49c1-9770-746d5262b5c5"));
    }

    @Test
    public void uppercaseUuidIsNotCanonical() {
        assertFalse(SiteBundle.uuid("08C4E7C2-1A1D-49C1-9770-746D5262B5C5"));
    }

    @Test
    public void shortenedUuidIsRejectedEvenIfJavaCanParseIt() {
        assertFalse(SiteBundle.uuid("1-1-1-1-1"));
    }

    @Test
    public void traversalAndAbsolutePathsAreRejected() {
        assertFalse(SiteBundle.uuid("../../private"));
        assertFalse(SiteBundle.uuid("/tmp/private"));
        assertFalse(SiteBundle.uuid("C:/private"));
    }

    @Test
    public void missingOrEmptyValueIsRejected() {
        assertFalse(SiteBundle.uuid(null));
        assertFalse(SiteBundle.uuid(""));
    }

    @Test
    public void suffixCannotEscapeTheCanonicalIdentifier() {
        assertFalse(SiteBundle.uuid("08c4e7c2-1a1d-49c1-9770-746d5262b5c5/../private"));
        assertFalse(SiteBundle.uuid("08c4e7c2-1a1d-49c1-9770-746d5262b5c5.json"));
    }
}
