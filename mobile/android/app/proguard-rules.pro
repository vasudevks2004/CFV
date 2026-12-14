# XML inflation and manifest components are retained by AGP's generated rules.
# Keep source lines for useful, locally retraceable crash reports; optimize the
# application normally rather than retaining the whole package.
-keepattributes SourceFile,LineNumberTable

# The existing release-only review APK invokes these compatibility entry points.
# Tests are packaged separately, so R8 cannot see those method calls itself.
-keepclassmembers class ai.naadan.mobile.MainActivity {
    static boolean engineAvailable(org.json.JSONObject);
    static java.lang.String phoneStatus(android.content.Context, boolean, boolean, boolean, boolean, boolean, boolean, boolean, boolean);
    static boolean hasSavedWorkResult(java.lang.String, java.lang.String, org.json.JSONArray);
}
