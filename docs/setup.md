# Preparar a VM Ubuntu 22.04 (VirtualBox)

Feito uma vez por máquina virtual. Com a VM pronta, siga o passo a passo do `README.md`.

## 1. Importar a VM

1. Instale o **VirtualBox 7.x** (virtualbox.org) e o **7-Zip** (7-zip.org).
2. Extraia `Ubuntu_22.04_VB.7z` para uma pasta fixa, ex.: `C:\VMs\Ubuntu2204\`. São dois
   arquivos (~10 GB): `Ubuntu_22.04_VB_LinuxVMImages.COM.vbox` e `....vdi`.
3. VirtualBox → **Máquina → Adicionar...** → escolha o `.vbox`.
4. **Configurações** da VM: Sistema → 4096 MB de RAM e 2 CPUs; Rede → NAT.
5. Inicie a VM. Login padrão do LinuxVMImages: usuário `ubuntu`, senha `ubuntu`.

Não é preciso atualizar o sistema (`apt upgrade`): o projeto foi validado na imagem
original (kernel 5.15.0-25, libfuse 3.10.5).

## 2. Desligar as atualizações automáticas

A imagem é de 2022 e tem centenas de pacotes desatualizados. Com as atualizações
automáticas ligadas, o Ubuntu baixa e instala esses pacotes sozinho, em segundo plano, pouco
depois de ligar a VM. Com 2 CPUs, isso deixa a área de trabalho travada por vários
minutos: o terminal para de responder e só volta quando o mouse se mexe
(`docs/validacao_vm.md`, seção "Travamento da VM").

```bash
sudo systemctl disable --now apt-daily.timer apt-daily-upgrade.timer
systemctl is-enabled apt-daily.timer apt-daily-upgrade.timer    # disabled / disabled
pgrep -a unattended-upgr || echo "nenhuma atualização em andamento"
```

Se o `pgrep` mostrar um processo, uma atualização já tinha começado: espere ela terminar
(ou reinicie a VM) antes de continuar. Interromper o `apt` no meio pode deixar pacotes
pela metade.

Para religar depois: `sudo systemctl enable --now apt-daily.timer apt-daily-upgrade.timer`.

## 3. Mouse e teclado no VirtualBox

- **Integração do mouse desligada:** menu **Entrada → Integração do Mouse**, deixando a
  opção **desmarcada** (atalho: tecla Host + I). Com ela marcada, o VirtualBox desenha o
  cursor na posição do mouse do Windows, e o ponteiro real do vmouse se move sem aparecer
  (os cliques acontecem, mas o cursor fica parado).
- Sem a integração, a VM prende o mouse quando você clica dentro dela. Para soltá-lo e
  voltar ao Windows, aperte a **tecla Host**: o **Ctrl direito** (o nome dela aparece no
  canto inferior direito da janela da VM; para trocar: Arquivo → Ferramentas →
  Preferências → Entrada).
- O **Ctrl+C** que desliga o ponteiro real deve ser feito com o **Ctrl esquerdo**, porque o
  direito fica com o VirtualBox.
- No console de texto (Ctrl+Alt+F3), o teclado começa no layout americano. Para usar o
  ABNT2: `sudo loadkeys br-abnt2`. Ctrl+Alt+F1 (ou F2) volta para a área de trabalho.

## 4. Desempenho

- Com Docker Desktop/WSL2 ativos no Windows, o VirtualBox roda sobre o Hyper-V (ícone de
  tartaruga verde): funciona, mas fica mais lento. Feche o Docker Desktop (Quit) antes de
  usar a VM.
- Mantenha 2 CPUs e 4 GB; feche programas pesados no Windows durante a apresentação.

## 5. Acesso pelo Windows via SSH (opcional)

Útil para copiar e colar comandos, ou para investigar a VM quando a área de trabalho não
responde.

```bash
sudo apt install -y openssh-server          # na VM
```

```powershell
# no Windows, com a VM ligada (NAT): porta 2222 do Windows -> porta 22 da VM
& "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe" controlvm "Ubuntu_22.04_VB_LinuxVMImages.COM" natpf1 "ssh,tcp,127.0.0.1,2222,,22"
ssh -p 2222 ubuntu@127.0.0.1
```

O painel gráfico não abre pelo SSH: ele precisa de um terminal da área de trabalho da VM.

## 6. Levar o projeto para a VM sem Git

Use a pasta compartilhada do VirtualBox (Dispositivos → Inserir imagem de CD dos
Adicionais para Convidado, instalar, reiniciar), copie a pasta para dentro da VM e siga o
`README.md` a partir do `cd` para a pasta copiada.
