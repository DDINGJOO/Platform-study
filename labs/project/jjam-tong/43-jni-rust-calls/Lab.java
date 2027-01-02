public class Lab {
    static native int score(int value);

    public static void main(String[] args) {
        System.load(args[0]);
        System.out.println(score(Integer.parseInt(args[1])));
    }
}
