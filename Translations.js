.pragma library

// Localized UI strings owned by the plugin (English canonical fallback + pt-PT).
var en = {
  "notice.revoked": "Session revoked (2101). Relink your account to refresh the server list.",
  "notice.relink": "Relink",
  "redesign.favorites.add": "Pin %1 to quick bar",
  "redesign.favorites.remove": "Unpin %1 from quick bar",
  "redesign.settings.hideDetails": "Hide connection details",
  "redesign.settings.privacyHint": "Mask your IP, location, provider and account name.",
  "account.relinkHint": "Connections keep working with cached servers. Relink to refresh live server load.",
  "account.relinkAction": "Relink account",
  "account.cancelRelink": "Cancel relinking",
  "account.heading": "ACCOUNT",
  "account.hidden": "Hidden",
  "account.generic": "CyberGhost account",
  "account.device": "This device",
  "account.cli": "CyberGhost CLI config",
  "account.sync": " · syncing servers %1",
  "account.live": " · live load",
  "account.relink": " · relink for live load",
  "account.logout": "Log out",
  "account.confirm": "Confirm log out",
  "account.disconnectLogout": "Disconnect & log out",
  "account.confirmTooltip": "Click again to forget this device's CyberGhost login",
  "account.logoutTooltip": "Forget this device's CyberGhost login. You will need your password to link it again.",

  "setup.blockedConnected": "Disconnect the VPN before linking an account.",
  "setup.blockedBusy": "Wait for the current operation to finish before linking an account.",
  "setup.heading": "SETUP",
  "setup.stepProgress": "Step %1 of 2",
  "setup.recheck": "Recheck setup",
  "setup.network": "NetworkManager",
  "setup.networkStopped": "CyberGhost runs its tunnel through NetworkManager, which is not running. Start it, then recheck.",
  "setup.networkDenied": "Your account is not permitted to manage NetworkManager connections.",
  "setup.account": "CyberGhost account",
  "setup.username": "Username or email",
  "setup.usernameAccessible": "CyberGhost username or email",
  "setup.password": "Password",
  "setup.passwordAccessible": "CyberGhost password",
  "setup.linking": "Linking account…",
  "setup.link": "Link account",
  "setup.linkTooltip": "Register this device with your CyberGhost account",
  "setup.privacy": "Your password goes to CyberGhost once and is never saved.",
  "setup.disconnectTunnel": "Disconnect existing tunnel",

  "switch.warning": "Could not prepare %1 with this VPN active. Disconnect and retry? Traffic may go outside the VPN during the retry and if it fails or you cancel.",
  "switch.rejected": "The server refused the connection to %1. Disconnecting may not help. Traffic may go outside the VPN during the retry and if it fails or you cancel.",
  "switch.keep": "Keep VPN",
  "switch.retry": "Disconnect and retry",
  "switch.cancel": "Cancel",
  "switch.cancelling": "Cancelling…",
  "switch.connecting": "Connecting…",
  "switch.unknown": "Status unknown",
  "status.off": "Not protected",
  "status.connectingTo": "Connecting to %1…",
  "status.disconnecting": "Disconnecting…",
  "notice.unknown": "VPN status could not be verified. Recheck before changing the connection.",
  "notice.legacy": "An unmanaged WireGuard interface named cyberghost is active. Disconnect it first.",
  "notice.noTraffic": "No traffic received for %1 min. The tunnel may be down.",
  "notice.recheck": "Recheck status",
  "notice.recheckAccessible": "Recheck VPN status",
  "notice.recheckTooltip": "Refresh setup and connection status without connecting (r)",
  "notice.dismiss": "Dismiss error",
  "notice.dismissAccessible": "Dismiss operation error",
  "notice.dismissTooltip": "Clear this message without changing the connection",

  "service.setupBusy": "Account linking is already in progress.",
  "service.setupCredentials": "Enter your CyberGhost username and password.",
  "service.setupTooLong": "Username and password must be 256 characters or fewer.",
  "service.setupTimeout": "Account linking timed out; the outcome is unknown. Recheck setup before retrying.",
  "service.clipboardFailure": "Could not copy the public IP. Check that wl-copy is installed.",
  "service.clipboardTimeout": "Clipboard copy timed out.",
  "service.switchCancelled": "Switch cancelled. The VPN is disconnected.",
  "service.daemonUnavailable": "VPN service unavailable. Recheck the connection.",
  "service.authorizationCancelled": "Authorization cancelled",
  "service.statusTimeout": "VPN status check timed out; current state is unknown.",
  "service.statusFailed": "VPN status check failed; current state is unknown.",
  "service.statusEmpty": "VPN status response was empty; current state is unknown.",
  "service.statusInvalid": "VPN status response was invalid; current state is unknown.",
  "service.operationTimeout": "VPN operation timed out; the outcome is unknown. Reconciliation is in progress.",
  "service.operationCancelled": "VPN operation cancelled; the outcome is unknown. Reconciliation is in progress.",
  "service.countryInvalid": "Unsupported country code",
  "service.serverInvalid": "CyberGhost returned an invalid server name.",
  "service.setupIncomplete": "Complete first-run setup before connecting.",
  "service.noPreferencesSaved": "Could not save preference changes to Omarchy shell settings."
};

var ptPT = {
  "redesign.favorites.add": "Fixar %1 na barra rápida",
  "redesign.favorites.remove": "Desafixar %1 da barra rápida",
  "redesign.settings.hideDetails": "Ocultar detalhes da ligação",
  "redesign.settings.privacyHint": "Oculta o IP, a localização, o fornecedor e o nome da conta.",
  "account.relinkHint": "As ligações continuam a funcionar com servidores em cache. Volta a associar para atualizar a carga em tempo real.",
  "notice.revoked": "Sessão revogada (2101). Volta a associar a conta para atualizar os servidores.",
  "notice.relink": "Associar",
  "account.relinkAction": "Voltar a associar conta",
  "account.cancelRelink": "Cancelar associação",
  "account.heading": "CONTA",
  "account.hidden": "Oculto",
  "account.generic": "Conta CyberGhost",
  "account.device": "Este dispositivo",
  "account.cli": "Configuração do CLI CyberGhost",
  "account.sync": " · a sincronizar servidores %1",
  "account.live": " · carga em tempo real",
  "account.relink": " · associar para carga em tempo real",
  "account.logout": "Sair",
  "account.confirm": "Confirmar saída",
  "account.disconnectLogout": "Desligar e sair",
  "account.confirmTooltip": "Clica novamente para remover a sessão CyberGhost deste dispositivo",
  "account.logoutTooltip": "Remove a sessão CyberGhost deste dispositivo. Precisarás da palavra-passe para voltares a associá-lo.",

  "setup.blockedConnected": "Desliga a VPN antes de associares uma conta.",
  "setup.blockedBusy": "Aguarda o fim da operação atual antes de associares uma conta.",
  "setup.heading": "CONFIGURAÇÃO",
  "setup.stepProgress": "Passo %1 de 2",
  "setup.recheck": "Verificar configuração",
  "setup.network": "NetworkManager",
  "setup.networkStopped": "O CyberGhost utiliza o NetworkManager para criar o túnel, mas o serviço não está a funcionar.",
  "setup.networkDenied": "A tua conta não tem permissão para gerir ligações no NetworkManager.",
  "setup.account": "Conta CyberGhost",
  "setup.username": "Utilizador ou email",
  "setup.usernameAccessible": "Utilizador ou email da conta CyberGhost",
  "setup.password": "Palavra-passe",
  "setup.passwordAccessible": "Palavra-passe da conta CyberGhost",
  "setup.linking": "A associar conta…",
  "setup.link": "Associar conta",
  "setup.linkTooltip": "Associar este dispositivo à tua conta CyberGhost",
  "setup.privacy": "A palavra-passe é enviada uma vez ao CyberGhost e nunca é guardada.",
  "setup.disconnectTunnel": "Desligar túnel existente",

  "switch.warning": "Não foi possível preparar a ligação a %1 com a VPN ativa. Desligar e tentar novamente? O tráfego pode passar fora da VPN durante a tentativa e se esta falhar ou for cancelada.",
  "switch.rejected": "O servidor recusou a ligação a %1. Desligar pode não resolver o problema. O tráfego pode passar fora da VPN durante a nova tentativa e se esta falhar ou for cancelada.",
  "switch.keep": "Manter VPN",
  "switch.retry": "Desligar e tentar de novo",
  "switch.cancel": "Cancelar",
  "switch.cancelling": "A cancelar…",
  "switch.connecting": "A ligar…",
  "switch.unknown": "Estado desconhecido",
  "status.off": "Sem proteção",
  "status.connectingTo": "A ligar a %1…",
  "status.disconnecting": "A desligar…",
  "notice.unknown": "Não foi possível verificar o estado da VPN. Volta a verificar antes de alterar a ligação.",
  "notice.legacy": "Existe uma interface WireGuard cyberghost não gerida ativa. Desliga-a primeiro.",
  "notice.noTraffic": "Sem tráfego recebido há %1 min. O túnel poderá estar inativo.",
  "notice.recheck": "Verificar estado",
  "notice.recheckAccessible": "Verificar estado da VPN",
  "notice.recheckTooltip": "Atualizar o estado da configuração e da ligação, sem estabelecer ligação (r)",
  "notice.dismiss": "Dispensar erro",
  "notice.dismissAccessible": "Dispensar erro da operação",
  "notice.dismissTooltip": "Limpar esta mensagem sem alterar a ligação",

  "service.setupBusy": "A associação da conta já está em curso.",
  "service.setupCredentials": "Introduz o utilizador e a palavra-passe da tua conta CyberGhost.",
  "service.setupTooLong": "O utilizador e a palavra-passe não podem ter mais de 256 caracteres.",
  "service.setupTimeout": "A associação da conta excedeu o tempo limite e o resultado é desconhecido.",
  "service.clipboardFailure": "Não foi possível copiar o IP público. Verifica se o wl-copy está instalado.",
  "service.clipboardTimeout": "A cópia para a área de transferência excedeu o tempo limite.",
  "service.switchCancelled": "Troca cancelada. A VPN está desligada.",
  "service.daemonUnavailable": "Serviço VPN indisponível. Volta a verificar a ligação.",
  "service.authorizationCancelled": "Autorização cancelada",
  "service.statusTimeout": "A verificação do estado da VPN excedeu o tempo limite; o estado atual é desconhecido.",
  "service.statusFailed": "A verificação do estado da VPN falhou; o estado atual é desconhecido.",
  "service.statusEmpty": "A resposta do estado da VPN estava vazia; o estado atual é desconhecido.",
  "service.statusInvalid": "A resposta do estado da VPN era inválida; o estado atual é desconhecido.",
  "service.operationTimeout": "A operação VPN excedeu o tempo limite; a reconciliação está em curso.",
  "service.operationCancelled": "A operação VPN foi cancelada; a reconciliação está em curso.",
  "service.countryInvalid": "Código de país não suportado",
  "service.serverInvalid": "O CyberGhost devolveu um nome de servidor inválido.",
  "service.setupIncomplete": "Conclui a configuração inicial antes de estabelecer ligação.",
  "service.noPreferencesSaved": "Não foi possível guardar as preferências nas definições do Omarchy."
};

function t(key, language, values) {
  var code = String(language || "").toLowerCase().replace("_", "-");
  var catalog = code === "pt" || code === "pt-pt" ? ptPT : en;
  var result = catalog[key] !== undefined ? catalog[key] : (en[key] !== undefined ? en[key] : String(key));
  if (values !== undefined && values !== null) {
    var args = Array.isArray(values) ? values : [values];
    for (var i = 0; i < args.length; i++)
      result = result.replace("%" + (i + 1), String(args[i]));
  }
  return result;
}

var serviceMessages = {};
for (var key in en) {
  if (key.indexOf("service.") === 0)
    serviceMessages[en[key]] = key;
}

function message(raw, language) {
  if (raw === undefined || raw === null) return "";
  var source = String(raw);
  var key = serviceMessages[source];
  return key !== undefined ? t(key, language) : source;
}
