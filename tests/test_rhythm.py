"""O ritmo do envio pelo cabo, contra um DBI simulado com os números medidos num Switch de verdade."""

from pathlib import Path

import pytest

from cartucho.rhythm import FINAL_BLOCK, LATE_ANSWER, LONGEST_FINAL, LONGEST_PAUSE, MB, Rhythm

BLOCK = 256 * 1024
LOST = 3.0  # segundos de silêncio até a resposta se perder


class Dbi:
    """Recebe a ``link`` por segundo, instala a ``speed`` e segura o envio quando a memória enche."""

    def __init__(self, link=39 * MB, speed=20 * MB, memory=1000 * MB):
        self.link, self.speed, self.memory = link, speed, memory
        self.now = 0.0
        self.swing = lambda now: 1.0  # quanto a velocidade varia com o tempo
        self.rhythm = Rhythm(clock=lambda: self.now)

    def send(self, name, total):
        """Devolve (duração do envio, segundos calado até responder ou None se perdeu)."""
        began, waiting, sent, self.pauses = self.now, 0.0, 0, []
        sending = self.rhythm.start(Path(name))
        wait = sending(0, total)
        while sent < total:
            speed = self.speed * self.swing(self.now - began)
            size = min(FINAL_BLOCK if wait else BLOCK, total - sent)
            spent = max(size / self.link, (waiting + size - self.memory) / speed)
            sent += size
            wait = sending(sent, total)
            self.pauses.append(wait)
            self.now += spent + wait
            waiting = max(waiting + size - (spent + wait) * speed, 0.0)
        took, answer = self.now - began, waiting / speed + 1.7
        lost = answer > LOST
        self.now += 63 if lost else answer
        self.rhythm.learn(sending, None if lost else answer)
        return took, None if lost else answer


@pytest.mark.parametrize("name, total, speed", [
    ("Undertale.nsp", 181 * MB, 21 * MB), ("Shovel Knight.nsz", 103 * MB, 6.4 * MB), ("Jogo.xci", 74 * MB, 21 * MB),
])
def test_o_dbi_alcanca_o_envio_e_a_resposta_chega(name, total, speed):
    dbi = Dbi(speed=speed)
    took, answer = dbi.send(name, total)
    assert answer is not None and answer <= LATE_ANSWER
    assert took < total / speed * 1.4  # quase o tempo que o DBI leva de qualquer jeito
    assert max(dbi.pauses) <= LONGEST_PAUSE  # o cabo nunca fica parado


def test_so_o_final_vai_devagar():
    dbi = Dbi()
    dbi.send("Jogo.nsp", 181 * MB)
    assert not any(dbi.pauses[:600])  # os primeiros 157 MB


@pytest.mark.parametrize("speed", [3 * MB, 15 * MB, 21 * MB])
def test_num_jogo_grande_mede_a_velocidade_no_proprio_envio(speed):
    dbi = Dbi(speed=speed, memory=120 * MB)
    took, answer = dbi.send("Jogo grande.nsz", 3000 * MB)
    assert answer is not None and took < 3000 * MB / speed * 1.1
    assert dbi.rhythm.speeds[True] == 6 * MB  # vale só para aquele jogo


@pytest.mark.parametrize("memory", [40, 80, 140])
@pytest.mark.parametrize("swing", [
    lambda now: 1.4 if now % 16 < 8 else 0.7,  # oscila, como no Smash Bros (12 a 25 MB/s)
    lambda now: 1.3 if now < 200 else 0.9,  # começa bem e vai cansando
    lambda now: 0.8 if now < 200 else 1.2,
], ids=["oscila", "cansa", "acelera"])
def test_num_jogo_de_11_gb_a_velocidade_que_varia_nao_atrapalha(swing, memory):
    dbi = Dbi(speed=17 * MB, memory=memory * MB)
    dbi.swing = swing
    took, answer = dbi.send("Smash.nsz", 11_554 * MB)
    assert answer is not None and took < 11_554 / 17 * 1.25


def test_dragon_ball_com_a_velocidade_quase_constante():
    # A curva gravada em 2026-12-25: a memória enche em 3 segundos e o envio
    # segue entre 17 e 24 MB/s até o último byte. O aviso se perdeu.
    seen = [21, 19, 19, 20, 20, 18, 23, 20, 24, 23, 20, 18, 17, 20, 17]
    dbi = Dbi(link=55 * MB, speed=1 * MB, memory=80 * MB)
    dbi.swing = lambda now: seen[min(int(now // 20), 14)]
    took, answer = dbi.send("DRAGON BALL.nsz", 6073 * MB)
    assert answer is not None and took < 306 + 15


def test_cabo_mais_lento_que_o_dbi_nao_ganha_espera():
    dbi = Dbi(link=5 * MB)
    took, answer = dbi.send("Jogo.nsp", 100 * MB)
    assert answer is not None and took == pytest.approx(20, abs=0.5) and not any(dbi.pauses)


@pytest.mark.parametrize("speed", [6 * MB, 12 * MB, 35 * MB])
def test_aprende_a_velocidade_com_as_respostas(speed):
    dbi = Dbi(speed=speed)
    answers = [dbi.send("Jogo.nsp", 150 * MB)[1] for _ in range(10)]
    assert None not in answers[-4:]
    assert speed * 0.5 < dbi.rhythm.speeds[False] < speed * 1.4
    assert dbi.rhythm.speeds[True] == 6 * MB  # os comprimidos têm a sua


def test_arquivo_pequeno_nao_ensina_nada():
    dbi = Dbi()
    for answer in (0.1, 2.9, None):
        sending = dbi.rhythm.start(Path("DLC.nsp"))
        sending(0, 1000)
        dbi.rhythm.learn(sending, answer)
    assert dbi.rhythm.speeds == Rhythm().speeds


def test_a_espera_do_final_tem_limite():
    dbi = Dbi(link=1 * MB)
    dbi.rhythm.speeds[True] = 0.1 * MB
    took, _ = dbi.send("Jogo.nsz", 100 * MB)  # na conta, faltariam 15 minutos
    assert took < 100 + LONGEST_FINAL + 5


def test_arquivo_vazio():
    assert Rhythm().start(Path("a.nsp"))(0, 0) == 0
