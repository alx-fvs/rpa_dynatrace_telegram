# Monitoramento Proativo de Servidores (RPA + Dynatrace + SQL Server + Telegram)

Automação desenvolvida em Python para monitorar proativamente o uso de CPU e memória de 13 servidores críticos dedicados a pipelines de ETL/Data Lake e cargas de Machine Learning, disparando alertas automáticos no Telegram antes que gargalos comprometam o SLA diário.

## Problema de Negócio
Em horários de pico, servidores de processamento apresentavam gargalos de CPU e memória que interrompiam jobs críticos de atualização do Data Lake — base que alimentava dashboards executivos e operacionais com exigência de atualização no mesmo dia. Era necessário detectar anomalias em janelas curtas (5 e 10 minutos) para permitir reação rápida (reagendamento de rotinas no Jenkins, refatoração de scripts ou execução contingencial).

## Arquitetura do Fluxo
1. **Coleta (RPA / Selenium Headless):** `scraper.py` acessa periodicamente as visões de monitoramento via Edge WebDriver em modo *headless*, com retentativa progressiva em caso de *timeout* (30s, 45s e 60s).
2. **Tratamento e Persistência (Python + `pyodbc`):** Extrai e normaliza métricas de `Host`, `CPU usage` e `Memory used`, gravando o histórico com *timestamp* no Microsoft SQL Server via inserção parametrizada em lote (`executemany`).
3. **Avaliação de Limiares Dinâmicos (T-SQL + CMDB):** `alerts.py` consulta o último registro de cada servidor dentro da janela configurada (5 ou 10 minutos) usando CTE, cruza com o cadastro de aplicações (CMDB/APM) e compara os valores contra limiares customizados por host (padrão de 90% quando não especificado).
4. **Notificação Proativa (Bot Telegram):** Envia alertas formatados diretamente para os grupos operacionais responsáveis por cada aplicação.

## Stack Tecnológica
- **Linguagem:** Python 3
- **RPA & Web Scraping:** Selenium WebDriver (Edge Headless), `webdriver-manager`
- **Banco de Dados:** Microsoft SQL Server, T-SQL (CTEs e joins explícitos), `pyodbc`
- **Alertas & Configuração:** `pyTelegramBotAPI` (`telebot`), `python-dotenv`

## Como Configurar e Executar
> **Nota de confidencialidade:** Todos os links, credenciais, nomes de tabelas internas, hostnames e IDs de grupos foram removidos desta versão de portfólio e substituídos por variáveis de ambiente e arquivos de exemplo.

1. Instale as dependências:
   ```bash
   pip install -r requirements.txt
