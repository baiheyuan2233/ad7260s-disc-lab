import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.Reference;
import java.io.PrintWriter;
import java.io.FileWriter;
import java.util.HashSet;
import java.util.Set;

public class AnalyzeAD7260S extends GhidraScript {
    @Override
    public void run() throws Exception {
        String outPath = "<USER_HOME>\\.gemini\\antigravity\\scratch\\ad7260s-research\\ghidra_analysis.txt";
        PrintWriter out = new PrintWriter(new FileWriter(outPath));
        out.println("=== Ghidra V850ES Analysis of AD-7260S 1.61 ===");
        out.println("Functions found: " + currentProgram.getFunctionManager().getFunctionCount());

        // Ensure entry point 0x122660 is disassembled
        Address entry = toAddr(0x122660);
        disassemble(entry);
        createFunction(entry, "reset_entry_122660");

        DecompInterface decomp = new DecompInterface();
        decomp.openProgram(currentProgram);

        // Check XREFs to AD-7260S Inquiry strings and G265
        long[] targets = new long[] { 0x07D523L, 0x07D533L, 0x08197FL, 0x0819C8L, 0x076408L };
        Set<Function> interestingFuncs = new HashSet<>();

        for (long t : targets) {
            Address addr = toAddr(t);
            out.println("\n--- XREFs to 0x" + Long.toHexString(t) + " ---");
            Reference[] refs = getReferencesTo(addr);
            out.println("Count: " + refs.length);
            for (Reference r : refs) {
                Function f = getFunctionContaining(r.getFromAddress());
                out.println("  from 0x" + r.getFromAddress() + " (" + r.getReferenceType() + ") in func: " + (f != null ? f.getName() + "@" + f.getEntryPoint() : "NONE"));
                if (f != null) {
                    interestingFuncs.add(f);
                    // Also add callers of f!
                    for (Function caller : f.getCallingFunctions(monitor)) {
                        out.println("    caller: " + caller.getName() + "@" + caller.getEntryPoint());
                        interestingFuncs.add(caller);
                    }
                }
            }
        }

        // Also scan for functions that compare against 0xCB (NEC vendor RAM/Flash opcode) or 0x51/0x52
        out.println("\n=== Decompiling interesting functions (" + interestingFuncs.size() + ") ===");
        int count = 0;
        for (Function f : interestingFuncs) {
            if (count++ >= 12) break;
            out.println("\n================ " + f.getName() + " @ " + f.getEntryPoint() + " ================");
            DecompileResults res = decomp.decompileFunction(f, 30, monitor);
            if (res != null && res.decompileCompleted()) {
                out.println(res.getDecompiledFunction().getC());
            } else {
                out.println("[Decompile failed]");
            }
        }

        out.close();
        println("Wrote analysis to " + outPath);
    }
}
