package ai.naadan.mobile;

/** Shared dependencies, without owning activity state or lifecycle. */
abstract class MobileComponent {
    final MobileSession session;
    final MobileState modelState;
    final MainActivity activity;

    MobileComponent(MobileSession session) {
        this.session = session;
        this.modelState = session.modelState;
        this.activity = session.activity;
    }
}
