using System.Runtime.InteropServices;

// NX2Android 的 spv_precise 标量路径。动态数值先排除 NaN，再用 NMin、NMax 或 NClamp。
static class Spirv
{
    public static uint Write(BinaryWriter file, byte[] bytes, int stage)
    {
        var words = MemoryMarshal.Cast<byte, uint>(bytes);
        uint next = words[3], boolean = 0, scalar = 0, locations = 0;
        var numbers = new bool[next];
        var bits = new uint[next];
        int functions = 0;
        bool affected = false;
        for (int i = 5; i < words.Length; i += (int)(words[i] >> 16))
        {
            var op = words[i..];
            switch (op[0] & 65535)
            {
                case 71 when op[2] == 30 && op[3] < 32: // Location
                    bits[op[1]] = 1u << (int)op[3];
                    break;
                case 59 when op[3] == (stage == 0 ? 1 : 3): // 顶点输入或像素输出
                    locations |= bits[op[2]];
                    break;
                case 20: boolean = op[1]; break;
                case 22: scalar = op[1]; break;
                case 43 when op[1] == scalar:
                    numbers[op[2]] = !float.IsNaN(BitConverter.UInt32BitsToSingle(op[3]));
                    break;
                case 46: numbers[op[2]] = true; break;
                case 54 when functions == 0: functions = i; break;
                case 12 when op[4] is 37 or 40 or 43: affected = true; break;
            }
        }
        if (!affected)
        {
            file.Write(bytes);
            return locations;
        }

        long start = file.BaseStream.Position;
        file.Write(bytes.AsSpan(0, functions * 4));
        if (boolean == 0)
        {
            boolean = next++;
            file.Write(2u << 16 | 20); // OpTypeBool
            file.Write(boolean);
        }
        int pending = functions;
        for (int i = functions; i < words.Length; i += (int)(words[i] >> 16))
        {
            var op = words[i..];
            if ((op[0] & 65535) != 12 || op[4] is not (37 or 40 or 43)) continue;
            file.Write(MemoryMarshal.AsBytes(words[pending..i]));
            pending = i + (int)(op[0] >> 16);
            uint a = Numeric(op[1], op[5], op[6]);
            uint b = Numeric(op[1], op[6], op[5]);
            file.Write(MemoryMarshal.AsBytes(op[..4]));
            file.Write(op[4] == 37 ? 79u : op[4] == 40 ? 80u : 81u);
            file.Write(a);
            file.Write(b);
            if (op[4] == 43) file.Write(op[7]); // 饱和上下界均为常量
        }
        file.Write(MemoryMarshal.AsBytes(words[pending..]));
        long end = file.BaseStream.Position;
        file.BaseStream.Position = start + 12;
        file.Write(next);
        file.BaseStream.Position = end;
        return locations;

        uint Numeric(uint type, uint value, uint fallback)
        {
            if (numbers[value]) return value;
            uint nan = next++, selected = next++;
            file.Write(4u << 16 | 156); // OpIsNan
            file.Write(boolean);
            file.Write(nan);
            file.Write(value);
            file.Write(6u << 16 | 169); // OpSelect
            file.Write(type);
            file.Write(selected);
            file.Write(nan);
            file.Write(fallback);
            file.Write(value);
            return selected;
        }
    }
}
