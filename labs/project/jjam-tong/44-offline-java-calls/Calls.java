import com.sun.source.tree.*;
import com.sun.source.util.*;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import javax.lang.model.element.*;
import javax.tools.*;

/** 소스에서 호출 대상을 찾는다. 승인 목록의 JAR만 클래스 경로에 넣는다.
 *  java Calls 소스폴더 JAR폴더 승인목록 [--no-approval | --no-manifest-check] */
public class Calls {
    public static void main(String[] args) throws Exception {
        Path src = Path.of(args[0]), lib = Path.of(args[1]), approved = Path.of(args[2]);
        List<String> flags = List.of(args).subList(3, args.length);
        boolean check = !flags.contains("--no-approval");
        List<String> jars = new ArrayList<>();
        if (check) {
            for (String line : Files.readAllLines(approved)) {
                String[] entry = line.split("  ", 2);                 // sha256  파일 이름
                Path jar = lib.resolve(entry[1]);
                if (!Files.exists(jar)) stop(3, "unknown", "승인한 JAR이 없음: " + entry[1]);
                if (!sha256(jar).equals(entry[0])) stop(5, "rejected", "승인한 지문과 다름: " + entry[1]);
                if (!flags.contains("--no-manifest-check") && hasClassPath(jar)) stop(4, "unsupported", "매니페스트가 다른 JAR을 불러옴: " + entry[1]);
                jars.add(jar.toString());
            }
        } else {
            try (var files = Files.list(lib)) { files.map(Path::toString).filter(f -> f.endsWith(".jar")).sorted().forEach(jars::add); }
        }
        List<Path> sources;
        try (var files = Files.walk(src)) { sources = files.filter(f -> f.toString().endsWith(".java")).sorted().toList(); }
        JavaCompiler javac = ToolProvider.getSystemJavaCompiler();
        var problems = new DiagnosticCollector<JavaFileObject>();
        var files = javac.getStandardFileManager(problems, null, null);
        // -proc:none: 분석하려고 연 JAR 안의 애너테이션 처리기를 실행하지 않는다.
        var task = (JavacTask) javac.getTask(null, files, problems,
            List.of("-proc:none", "-classpath", String.join(java.io.File.pathSeparator, jars)), null, files.getJavaFileObjectsFromPaths(sources));
        var units = task.parse();
        task.analyze();
        Trees trees = Trees.instance(task);
        int[] unresolved = {0};
        for (CompilationUnitTree unit : units) new TreePathScanner<Void, String>() {
            @Override public Void visitMethod(MethodTree m, String from) { return super.visitMethod(m, m.getName().toString()); }
            @Override public Void visitMethodInvocation(MethodInvocationTree call, String from) {
                Element target = trees.getElement(getCurrentPath());
                boolean known = target instanceof ExecutableElement && target.asType().getKind() == javax.lang.model.type.TypeKind.EXECUTABLE;
                if (!"super".equals(call.getMethodSelect().toString())) {
                    if (!known) unresolved[0]++;
                    System.out.println("  " + from + " -> " + (known ? target.getEnclosingElement() + "." + target : "해석 못 함: " + call.getMethodSelect()));
                }
                return super.visitMethodInvocation(call, from);
            }
        }.scan(unit, "?");
        System.out.println("  상태: " + (unresolved[0] == 0 ? "resolved" : "partial, 해석 못 한 호출 " + unresolved[0] + "개"));
    }
    static boolean hasClassPath(Path p) throws Exception {
        try (var jar = new java.util.jar.JarFile(p.toFile())) {
            return jar.getManifest() != null && jar.getManifest().getMainAttributes().getValue("Class-Path") != null;
        }
    }
    static void stop(int code, String status, String why) { System.out.println("  상태: " + status + ", " + why); System.exit(code); }
    static String sha256(Path p) throws Exception { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(Files.readAllBytes(p))); }
}
