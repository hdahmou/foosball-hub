import numpy as np

y = np.linspace(0.001, 0.999, num=10)
vect = np.log(y/(1-y))/7
vect = np.append(vect, [1.5, 1.8, 2.1])

def win_proba(D, A=400, B=10):
    '''
    This function returns the winning probability given the Elo's formula.
    D = Elo Player 1 - Elo Player 2 
    Output = Winning probability of Player 1
    '''
    return (1/(1+np.pow(B,(-D/A))))


def compute_new_elo(player_elo, teammate_elo, opponent1_elo, opponent2_elo, team_score, opponent_score, K=20, A=400, B=10, beta=1/2): 
    #Elos
    elo_team = (player_elo + teammate_elo)/2
    elo_op_team = (opponent1_elo + opponent2_elo)/2
    elo_diff = elo_team-elo_op_team
    #Win status and difference of points
    W = int(team_score-opponent_score > 0)
    Wdiff = 13 if abs(team_score-opponent_score) > 13 else abs(team_score-opponent_score)
    #Pure elo
    elo_gain = K*(W - win_proba(elo_diff, A = A, B = B))*(1+(beta * vect[abs(Wdiff)-1]))
    #League bonus
    if player_elo > 1200:
        bonus = 0
    elif player_elo > 1100:
        bonus = 3
    elif player_elo > 1050:
        bonus = 5
    else:
        bonus = 10
    #Update of elo
    if elo_gain+bonus < 0 and player_elo < 1050:
        return player_elo + 0

    return player_elo + elo_gain + bonus