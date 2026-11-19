# Setup do ambiente (VM Ubuntu 22.04 no VirtualBox)

## 1. Preparar o Windows

1. Instalar o **VirtualBox 7.x** (virtualbox.org) e o **7-Zip** (7-zip.org).
2. Extrair `Downloads\Ubuntu_22.04_VB.7z` para uma pasta fixa, ex.: `C:\VMs\Ubuntu2204\`
   (botão direito → 7-Zip → Extrair aqui). São 2 arquivos, ~10 GB:
   - `Ubuntu_22.04_VB_LinuxVMImages.COM.vbox` (configuração da VM)
   - `Ubuntu_22.04_VB_LinuxVMImages.COM.vdi` (disco, Ubuntu já instalado)
3. VirtualBox → **Máquina → Adicionar...** → escolher o `.vbox`.
4. **Configurações** da VM: Sistema → 4096 MB de RAM e 2 CPUs; Rede → NAT.
5. Iniciar. Login padrão do LinuxVMImages: usuário `ubuntu`, senha `ubuntu`
   (se não entrar, conferir na página de download da imagem). Trocar a senha com `passwd`.

> Com Docker Desktop/WSL2 ativos, o VirtualBox roda sobre o Hyper-V (ícone de tartaruga verde).
> Funciona, só fica mais lento. Se incomodar, feche o Docker Desktop antes de usar a VM.

## 2. Atualizar a VM

A imagem é de abril/2022, então atualize antes de tudo:

```bash
sudo apt update && sudo apt upgrade -y
sudo reboot
```

## 3. Levar o projeto para a VM

**Opção A — Git (recomendada, o projeto exige versionamento):**
criar um repositório no GitHub, dar push da pasta do Windows e, na VM:

```bash
sudo apt install -y git
git clone https://github.com/<usuario>/projeto-cuse-vbuf.git
cd projeto-cuse-vbuf
```

**Opção B — Pasta compartilhada:** Dispositivos → Inserir imagem de CD dos Adicionais para
Convidado → instalar → Configurações → Pastas Compartilhadas (montagem automática) →
`sudo usermod -aG vboxsf $USER` → reiniciar. Copie a pasta para o home da VM
(compilar direto na pasta compartilhada pode dar problema de permissão).

## 4. Dependências e módulo CUSE

```bash
bash scripts/setup_env.sh
```

Esperado no final: uma linha `cuse ...` do `lsmod`, `/dev/cuse` existindo e versão `3.10.x`.
O script também instala regras udev que deixam `/dev/vbuf` e `/dev/vmouse` com modo `0666`.
Tire um print disso: é evidência da Sprint 1.

## 5. Primeiro teste

```bash
make
make run              # terminal 1 — deixa o daemon rodando
make test             # terminal 2
```

## Problemas comuns

| Sintoma | Causa / solução |
|---|---|
| `fuse: device not found` / `cuse: ... No such file` | módulo não carregado: `sudo modprobe cuse` |
| `/dev/vbuf: Permission denied` | regra udev não aplicada: `sudo chmod 666 /dev/vbuf` |
| `/dev/vbuf` some ao fechar o terminal 1 | esperado: o dispositivo vive enquanto o daemon roda |
| `bash\r: No such file` nos scripts | arquivos com CRLF do Windows: `sed -i 's/\r$//' scripts/*.sh tests/*.sh` |
