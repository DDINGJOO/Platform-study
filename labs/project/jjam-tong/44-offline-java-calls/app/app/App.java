package app;
import dep.Mailer;
public class App {
    void notifyUser(String name) { Mailer.send(render(name)); }
    String render(String name) { return name.trim(); }
}
