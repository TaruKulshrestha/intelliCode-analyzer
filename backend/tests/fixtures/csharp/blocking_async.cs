using System.Threading.Tasks;

public class Demo {
    public void Run(Task<int> task) {
        var x = task.Result;
    }
}
