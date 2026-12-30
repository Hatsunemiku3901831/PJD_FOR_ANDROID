// 译码参数沿用 NX2Android 的 dmsh_xlate，限顶点、像素两个阶段。
using System.Runtime.InteropServices;
using Ryujinx.Common.Memory;
using Ryujinx.Graphics.Shader;
using Ryujinx.Graphics.Shader.Translation;

static class Program
{
    static int Main(string[] args)
    {
        string key = "";
        try
        {
            using var image = File.OpenRead(args[0]);
            var tasks = File.ReadAllLines(args[1]);
            using var file = new BinaryWriter(File.Create(args[2]));
            using var table = new MemoryStream();
            using var entry = new BinaryWriter(table);
            int count = tasks.Length - 1;
            file.Write("DMSV"u8);
            file.Write(1);
            file.Write(count);
            file.Seek(32 * count, SeekOrigin.Current);

            foreach (string row in tasks.Skip(1))
            {
                var fields = row.Split('\t');
                key = fields[0];
                int stage = int.Parse(fields[1]);
                image.Position = long.Parse(fields[2]);
                var code = new byte[int.Parse(fields[3])];
                image.ReadExactly(code);
                int constants = int.Parse(fields[4]);
                uint inputs = uint.Parse(fields[5]);
                var gpu = new Accessor(code, constants, inputs, fields[6] == "1");
                var flags = stage == 0 ? TranslationFlags.OptimizeConstantBufferAddress : 0;
                var options = new TranslationOptions(TargetLanguage.Spirv, TargetApi.Vulkan, flags);
                var program = Translator.CreateContext(0, gpu, options).Translate(false);

                int start = (int)file.BaseStream.Position;
                uint locations = Spirv.Write(file, program.BinaryCode, stage);
                int reflection = (int)file.BaseStream.Position;
                WriteReflection(file, program.Info, locations, inputs, code.AsSpan(code.Length - constants));
                entry.Write(Convert.ToUInt64(key, 16));
                entry.Write(stage);
                entry.Write(start);
                entry.Write(reflection - start);
                entry.Write(reflection);
                entry.Write((int)file.BaseStream.Position - reflection);
                entry.Write(0);
            }
            file.Seek(12, SeekOrigin.Begin);
            table.WriteTo(file.BaseStream);
            return 0;
        }
        catch (Exception error)
        {
            Console.Error.WriteLine($"着色器 {key} 翻译失败，{error.Message}");
            return 1;
        }
    }

    // 按 SPIR-V 声明顺序写 dmsv_refl，资源编号取自译码结果。只收普通二维、立方体纹理。
    static void WriteReflection(BinaryWriter file, ShaderProgramInfo info, uint locations,
                                uint inputs, ReadOnlySpan<byte> constants)
    {
        file.Write(1 + info.CBuffers.Count + info.SBuffers.Count + info.Textures.Count);
        file.Write(constants.Length);
        file.Write(locations);
        file.Write(0);
        file.Write(inputs);
        Binding(0, 0, 0, -1); // support_buffer
        foreach (var c in info.CBuffers.OrderBy(c => c.Binding))
        {
            if (c.Slot == 1) Binding(2, 0, c.Binding, -1);
            else if (c.Slot < 3) Binding(3, 0, c.Binding, c.Slot);
            else Binding(1, 0, c.Binding, c.Slot - 3);
        }
        foreach (var s in info.SBuffers.OrderBy(s => s.Binding))
            Binding(4, 1, s.Binding, (s.SbCbOffset * 4 - 0x110) / 16);
        foreach (var t in info.Textures.OrderBy(t => t.Binding))
            Binding(7, 2, t.Binding, (t.HandleIndex * 4 - 0x20) / 8, t.Type == SamplerType.TextureCube ? 3 : 1);
        file.Write(constants);

        void Binding(byte kind, byte desc, int binding, int register, int dimension = 255)
        {
            file.Write(kind);
            file.Write(desc);
            file.Write((byte)dimension);
            file.Write((byte)0);
            file.Write((ushort)binding);
            file.Write((ushort)1);
            file.Write((short)register);
            file.Write((byte)(kind == 7 ? 1 : 0));
            file.Write((byte)0);
            file.Write(-1);
            file.Write(0);
        }
    }
}

sealed class Accessor(byte[] code, int constants, uint inputs, bool earlyZ) : IGpuAccessor
{
    int binding = 1;

    public ReadOnlySpan<ulong> GetCode(ulong address, int minimumSize) =>
        MemoryMarshal.Cast<byte, ulong>(code.AsSpan((int)address));
    public uint ConstantBuffer1Read(int offset) =>
        BitConverter.ToUInt32(code, code.Length - constants + offset);
    public SetBindingPair CreateConstantBufferBinding(int index) => new(0, binding++);
    public SetBindingPair CreateStorageBufferBinding(int index) => new(0, binding++);
    public SetBindingPair CreateImageBinding(int count, bool isBuffer) => new(0, (binding += count) - count);
    public SetBindingPair CreateTextureBinding(int count, bool isBuffer) => new(0, (binding += count) - count);
    public int QuerySamplerArrayLengthFromPool() => 32;
    public int QueryTextureArrayLengthFromBuffer(int slot) => 32;
    public int QueryTextureArrayLengthFromPool() => 32;
    public int QueryHostStorageBufferOffsetAlignment() => 256;
    public bool QueryHasUnalignedStorageBuffer() => true;
    public bool QueryHasConstantBufferDrawParameters() => true;
    public int QueryHostSubgroupSize() => 128;
    public int QueryHostGatherBiasPrecision() => 8;
    public bool QueryHostSupportsGeometryShaderPassthrough() => false;
    public bool QueryHostSupportsViewportMask() => false;
    public bool QueryHostSupportsRenderScale() => false;
    public bool QueryHostSupportsDepthClipControl() => false;
    public bool QueryHostReducedPrecision() => true;

    public GpuGraphicsState QueryGraphicsState()
    {
        Array32<AttributeType> attributes = default;
        for (int i = 0; i < 32; i++)
            if ((inputs & (1u << i)) != 0) attributes[i] = AttributeType.Uint;
        return new GpuGraphicsState(earlyZ, InputTopology.Triangles, false, TessPatchType.Triangles,
            TessSpacing.EqualSpacing, false, false, false, false, false, 1f, AlphaTestOp.Always,
            0f, attributes, false, default, false, false, true, false);
    }
}
